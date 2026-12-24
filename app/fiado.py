"""Cuentas de fiado: clientes, saldos y abonos."""
import sqlite3

from fastapi import HTTPException

from .conversiones import a_centavos, pesos
from .ventas import caja_abierta


def saldo(con, cliente_id):
    """Devuelve (fila con nombre, limite y saldo) o da 404."""
    fila = con.execute("""SELECT s.* FROM v_saldo_clientes s JOIN clientes c ON c.id = s.id
                          WHERE s.id = ? AND c.activo = 1""", (cliente_id,)).fetchone()
    if fila is None:
        raise HTTPException(404, "No existe ese cliente")
    return fila


def resumen(fila):
    return {"id": fila["id"], "nombre": fila["nombre"], "limite": pesos(fila["limite"]),
            "saldo": pesos(fila["saldo"])}


def lista(con):
    filas = con.execute("""SELECT s.* FROM v_saldo_clientes s JOIN clientes c ON c.id = s.id
                           WHERE c.activo = 1 ORDER BY s.nombre""")
    return [resumen(fila) for fila in filas]


def crear(con, datos, usuario):
    nombre = " ".join(datos.nombre.split())
    if not nombre:
        raise HTTPException(422, "Escribe el nombre del cliente")
    try:
        with con:
            nuevo = con.execute(
                """INSERT INTO clientes (nombre, limite, creado_por, creado_en)
                   VALUES (?, ?, ?, datetime('now', 'localtime'))""",
                (nombre, a_centavos(datos.limite), usuario["id"])).lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Ya hay un cliente con ese nombre")
    return resumen(saldo(con, nuevo))


def cuenta(con, cliente_id):
    """El cliente y sus movimientos, del más reciente al más antiguo."""
    cliente = saldo(con, cliente_id)
    movimientos = []
    for venta in con.execute("""SELECT id, total, fecha FROM ventas WHERE cliente_id = ?
                                AND metodo = 'fiado' AND estado = 'pagada'""", (cliente_id,)):
        nombres = [f[0] for f in con.execute(
            """SELECT p.nombre FROM venta_lineas l JOIN productos p ON p.id = l.producto_id
               WHERE l.venta_id = ? ORDER BY l.id""", (venta["id"],))]
        concepto = f"Compra ticket {venta['id']}: {', '.join(nombres[:3])}"
        if len(nombres) > 3:
            concepto += " y más"
        movimientos.append((venta["fecha"], concepto, venta["total"]))
    for abono in con.execute("SELECT monto, metodo, fecha FROM abonos WHERE cliente_id = ?",
                             (cliente_id,)):
        movimientos.append((abono["fecha"], f"Abono en {abono['metodo']}", -abono["monto"]))

    for d in con.execute(
            """SELECT d.venta_id, d.total, d.fecha FROM devoluciones d JOIN ventas v ON v.id = d.venta_id
               WHERE v.cliente_id = ? AND d.metodo = 'fiado' AND v.estado = 'pagada'""", (cliente_id,)):
        movimientos.append((d["fecha"], f"Devolución del ticket {d['venta_id']}", -d["total"]))

    acumulado = 0
    filas = []
    for fecha, concepto, monto in sorted(movimientos, key=lambda m: m[0]):
        acumulado += monto
        filas.append({"fecha": fecha, "concepto": concepto, "monto": pesos(monto),
                      "saldo": pesos(acumulado)})
    alta = con.execute("""SELECT u.nombre AS por, c.creado_en AS fecha FROM clientes c
                          JOIN usuarios u ON u.id = c.creado_por WHERE c.id = ?""",
                       (cliente_id,)).fetchone()
    return {**resumen(cliente), "alta": alta and dict(alta), "movimientos": filas[::-1]}


def abonar(con, cliente_id, datos, usuario):
    monto = a_centavos(datos.monto)
    con.execute("BEGIN IMMEDIATE")
    try:
        turno = caja_abierta(con)
        if turno is None:
            raise HTTPException(409, "Primero hay que abrir la caja")
        debe = saldo(con, cliente_id)["saldo"]
        if monto > debe:
            raise HTTPException(422, f"El abono es mayor que la deuda (${pesos(debe)})")
        con.execute("""INSERT INTO abonos (cliente_id, turno_id, usuario_id, metodo, monto)
                       VALUES (?, ?, ?, ?, ?)""",
                    (cliente_id, turno["id"], usuario["id"], datos.metodo, monto))
    except Exception:
        con.rollback()
        raise
    con.commit()
    return cuenta(con, cliente_id)
