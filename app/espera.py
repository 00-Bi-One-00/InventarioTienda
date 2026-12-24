"""Ventas en espera: se guarda el ticket sin cobrar ni mover el inventario."""
from fastapi import HTTPException

from .conversiones import cantidad, pesos
from .ventas import calcular


def guardar(con, datos, usuario):
    con.execute("BEGIN IMMEDIATE")
    try:
        filas = calcular(con, datos.lineas, usuario)
        venta_id = con.execute(
            """INSERT INTO ventas (estado, etiqueta, usuario_id, total)
               VALUES ('espera', 'Ticket ' || strftime('%H:%M', 'now', 'localtime'), ?, ?)""",
            (usuario["id"] if usuario else None, sum(f[-1] for f in filas))).lastrowid
        for fila in filas:
            con.execute(
                """INSERT INTO venta_lineas (venta_id, producto_id, cantidad, precio_unitario,
                       precio_normal, tipo_precio, importe) VALUES (?,?,?,?,?,?,?)""",
                (venta_id, *fila))
    except Exception:
        con.rollback()
        raise
    con.commit()
    return venta_id


def lista(con):
    filas = con.execute("""SELECT id, etiqueta, total FROM ventas
                           WHERE estado = 'espera' ORDER BY id""")
    return [{"id": f["id"], "etiqueta": f["etiqueta"], "total": pesos(f["total"])} for f in filas]


def sacar(con, venta_id):
    """Devuelve las líneas y quita el ticket, para que solo un equipo pueda retomarlo."""
    con.execute("BEGIN IMMEDIATE")
    try:
        if con.execute("SELECT 1 FROM ventas WHERE id = ? AND estado = 'espera'",
                       (venta_id,)).fetchone() is None:
            raise HTTPException(404, "Ese ticket ya no está en espera")
        lineas = [{
            "producto_id": l["producto_id"],
            "cantidad": cantidad(l["cantidad"]),
            "precio_especial": pesos(l["precio_unitario"]) if l["tipo_precio"] == "especial" else None,
        } for l in con.execute("SELECT * FROM venta_lineas WHERE venta_id = ? ORDER BY id",
                               (venta_id,))]
        con.execute("DELETE FROM venta_lineas WHERE venta_id = ?", (venta_id,))
        con.execute("DELETE FROM ventas WHERE id = ?", (venta_id,))
    except Exception:
        con.rollback()
        raise
    con.commit()
    return lineas
