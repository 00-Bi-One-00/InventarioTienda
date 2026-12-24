"""Reglas de venta: precios, mayoreo, cobro y descuento del inventario."""
from fastapi import HTTPException

from .conversiones import a_centavos, a_milesimas, cantidad, importe, pesos


def mayoreo(con, producto_id):
    return con.execute("""SELECT desde, precio FROM precios_mayoreo
                          WHERE producto_id = ? ORDER BY desde""", (producto_id,)).fetchall()


def caja_abierta(con):
    return con.execute("SELECT * FROM turnos WHERE cerrado_en IS NULL").fetchone()


def registrar(con, venta, usuario):
    """Guarda la venta completa o nada. `usuario` es None en una venta rápida."""
    # Toma el permiso de escritura desde el inicio (dos equipos pueden vender a la vez).
    con.execute("BEGIN IMMEDIATE")
    try:
        venta_id = _registrar(con, venta, usuario)
    except Exception:
        con.rollback()
        raise
    con.commit()
    return venta_id


def _registrar(con, venta, usuario):
    turno = caja_abierta(con)
    if turno is None:
        raise HTTPException(409, "Primero hay que abrir la caja")

    # El mayoreo cuenta el total del producto, aunque venga en varias líneas.
    totales = {}
    for linea in venta.lineas:
        totales[linea.producto_id] = totales.get(linea.producto_id, 0) + a_milesimas(linea.cantidad)

    filas = []
    for linea in venta.lineas:
        producto = con.execute("SELECT * FROM productos WHERE id = ? AND activo = 1",
                               (linea.producto_id,)).fetchone()
        if producto is None:
            raise HTTPException(404, f"No existe el producto {linea.producto_id}")
        milesimas = a_milesimas(linea.cantidad)
        if producto["unidad"] == "pieza" and milesimas % 1000:
            raise HTTPException(422, f"{producto['nombre']} se vende por pieza completa")

        normal = producto["precio"]
        precio, tipo = normal, "normal"
        for nivel in mayoreo(con, producto["id"]):
            if totales[producto["id"]] >= nivel["desde"]:
                precio, tipo = nivel["precio"], "mayoreo"
        if linea.precio_especial is not None:
            if usuario is None:
                raise HTTPException(403, "Para dar un precio especial hay que entrar con PIN")
            precio, tipo = a_centavos(linea.precio_especial), "especial"
        filas.append((producto["id"], milesimas, precio, normal, tipo, importe(precio, milesimas)))

    total = sum(fila[-1] for fila in filas)
    recibido = None
    if venta.metodo == "efectivo":
        recibido = total if venta.recibido is None else a_centavos(venta.recibido)
        if recibido < total:
            raise HTTPException(422, f"Faltan ${pesos(total - recibido)}")
    usuario_id = usuario["id"] if usuario else None

    venta_id = con.execute(
        """INSERT INTO ventas (estado, turno_id, usuario_id, metodo, total, recibido)
           VALUES ('pagada', ?, ?, ?, ?, ?)""",
        (turno["id"], usuario_id, venta.metodo, total, recibido)).lastrowid
    for producto_id, milesimas, precio, normal, tipo, subtotal in filas:
        con.execute(
            """INSERT INTO venta_lineas (venta_id, producto_id, cantidad, precio_unitario,
                   precio_normal, tipo_precio, importe) VALUES (?,?,?,?,?,?,?)""",
            (venta_id, producto_id, milesimas, precio, normal, tipo, subtotal))
        con.execute(
            """INSERT INTO movimientos_inventario (producto_id, tipo, cantidad, referencia, usuario_id)
               VALUES (?, 'venta', ?, ?, ?)""", (producto_id, -milesimas, venta_id, usuario_id))
    return venta_id


def detalle(con, venta_id):
    venta = con.execute("""SELECT v.*, u.nombre AS cajero FROM ventas v
                           LEFT JOIN usuarios u ON u.id = v.usuario_id WHERE v.id = ?""",
                        (venta_id,)).fetchone()
    if venta is None:
        raise HTTPException(404, "No existe esa venta")
    lineas = con.execute("""SELECT l.*, p.nombre FROM venta_lineas l
                            JOIN productos p ON p.id = l.producto_id
                            WHERE l.venta_id = ? ORDER BY l.id""", (venta_id,)).fetchall()
    cambio = None if venta["recibido"] is None else pesos(venta["recibido"] - venta["total"])
    return {
        "id": venta["id"],
        "fecha": venta["fecha"],
        "cajero": venta["cajero"] or "Venta rápida",
        "metodo": venta["metodo"],
        "total": pesos(venta["total"]),
        "recibido": None if venta["recibido"] is None else pesos(venta["recibido"]),
        "cambio": cambio,
        "lineas": [{
            "producto_id": linea["producto_id"],
            "nombre": linea["nombre"],
            "cantidad": cantidad(linea["cantidad"]),
            "precio": pesos(linea["precio_unitario"]),
            "precio_normal": pesos(linea["precio_normal"]),
            "tipo_precio": linea["tipo_precio"],
            "importe": pesos(linea["importe"]),
        } for linea in lineas],
    }
