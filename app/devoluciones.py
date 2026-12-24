"""Devoluciones de productos y cancelación de tickets."""
from fastapi import HTTPException

from .conversiones import a_milesimas, cantidad, pesos
from .inventario import escritura
from .ventas import caja_abierta


def _venta(con, venta_id):
    venta = con.execute(
        """SELECT v.*, u.nombre AS cajero, c.nombre AS cliente FROM ventas v
           LEFT JOIN usuarios u ON u.id = v.usuario_id
           LEFT JOIN clientes c ON c.id = v.cliente_id
           WHERE v.id = ? AND v.estado != 'espera'""", (venta_id,)).fetchone()
    if venta is None:
        raise HTTPException(404, "No existe ese ticket")
    return venta


def _lineas(con, venta_id):
    """Las líneas vendidas con lo que ya regresó de cada una."""
    return con.execute(
        """SELECT l.*, p.nombre, p.unidad,
                  COALESCE(SUM(d.cantidad), 0) AS devuelta, COALESCE(SUM(d.importe), 0) AS devuelto
           FROM venta_lineas l JOIN productos p ON p.id = l.producto_id
           LEFT JOIN devolucion_lineas d ON d.venta_linea_id = l.id
           WHERE l.venta_id = ? GROUP BY l.id ORDER BY l.id""", (venta_id,)).fetchall()


def del_dia(con):
    filas = con.execute(
        """SELECT v.id, v.fecha, v.total, v.metodo, v.estado, u.nombre AS cajero FROM ventas v
           LEFT JOIN usuarios u ON u.id = v.usuario_id
           WHERE v.estado != 'espera' AND date(v.fecha) = date('now', 'localtime')
           ORDER BY v.id DESC""")
    return [{"id": f["id"], "fecha": f["fecha"], "total": pesos(f["total"]), "metodo": f["metodo"],
             "estado": f["estado"], "cajero": f["cajero"] or "Venta rápida"} for f in filas]


def ticket(con, venta_id):
    venta = _venta(con, venta_id)
    turno = caja_abierta(con)
    lineas = _lineas(con, venta_id)
    return {
        "id": venta["id"], "fecha": venta["fecha"], "estado": venta["estado"],
        "cajero": venta["cajero"] or "Venta rápida", "metodo": venta["metodo"],
        "cliente": venta["cliente"], "total": pesos(venta["total"]),
        # Solo se cancela lo del turno abierto; lo anterior ya entró en un corte.
        "se_puede_cancelar": bool(
            venta["estado"] == "pagada" and turno and turno["id"] == venta["turno_id"]
            and not any(l["devuelta"] for l in lineas)),
        "lineas": [{
            "venta_linea_id": l["id"], "nombre": l["nombre"], "unidad": l["unidad"],
            "cantidad": cantidad(l["cantidad"]), "devuelta": cantidad(l["devuelta"]),
            "disponible": cantidad(l["cantidad"] - l["devuelta"]),
            "precio": pesos(l["precio_unitario"]), "importe": pesos(l["importe"]),
            "devuelto": pesos(l["devuelto"]),
        } for l in lineas],
    }


def _mover(con, producto_id, tipo, milesimas, venta_id, usuario_id):
    con.execute(
        """INSERT INTO movimientos_inventario (producto_id, tipo, cantidad, referencia, usuario_id)
           VALUES (?, ?, ?, ?, ?)""", (producto_id, tipo, milesimas, venta_id, usuario_id))


def devolver(con, datos, usuario):
    with escritura(con):
        turno = caja_abierta(con)
        if turno is None:
            raise HTTPException(409, "Primero hay que abrir la caja")
        venta = _venta(con, datos.venta_id)
        if venta["estado"] != "pagada":
            raise HTTPException(409, "Ese ticket está cancelado")
        lineas = {l["id"]: l for l in _lineas(con, venta["id"])}
        if len({d.venta_linea_id for d in datos.lineas}) != len(datos.lineas):
            raise HTTPException(422, "Un producto está repetido en la devolución")

        filas = []
        for pedida in datos.lineas:
            linea = lineas.get(pedida.venta_linea_id)
            if linea is None:
                raise HTTPException(404, "Ese producto no es de este ticket")
            milesimas = a_milesimas(pedida.cantidad)
            if linea["unidad"] == "pieza" and milesimas % 1000:
                raise HTTPException(422, f"{linea['nombre']} se devuelve por pieza completa")
            regresan = linea["devuelta"] + milesimas
            if regresan > linea["cantidad"]:
                queda = cantidad(linea["cantidad"] - linea["devuelta"])
                raise HTTPException(422, f"De {linea['nombre']} solo se puede devolver {queda}")
            # Se calcula sobre el acumulado para que varias partes nunca sumen de más.
            importe = ((linea["importe"] * regresan + linea["cantidad"] // 2) // linea["cantidad"]
                       - linea["devuelto"])
            filas.append((linea, milesimas, pedida.destino, importe))

        total = sum(f[3] for f in filas)
        devolucion = con.execute(
            """INSERT INTO devoluciones (venta_id, turno_id, usuario_id, metodo, motivo, total)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (venta["id"], turno["id"], usuario["id"], venta["metodo"], datos.motivo, total)).lastrowid
        for linea, milesimas, destino, importe in filas:
            con.execute(
                """INSERT INTO devolucion_lineas (devolucion_id, venta_linea_id, cantidad, destino, importe)
                   VALUES (?, ?, ?, ?, ?)""", (devolucion, linea["id"], milesimas, destino, importe))
            _mover(con, linea["producto_id"], "devolucion", milesimas, venta["id"], usuario["id"])
            if destino == "merma":   # regresa y se da de baja: queda el rastro de ambas cosas
                _mover(con, linea["producto_id"], "merma", -milesimas, venta["id"], usuario["id"])
    return {"id": devolucion, "total": pesos(total), "metodo": venta["metodo"],
            "cliente": venta["cliente"]}


def cancelar(con, venta_id, usuario):
    with escritura(con):
        if not ticket(con, venta_id)["se_puede_cancelar"]:
            raise HTTPException(409, "Solo se cancela un ticket de este turno y sin devoluciones")
        venta = _venta(con, venta_id)
        con.execute("UPDATE ventas SET estado = 'cancelada' WHERE id = ?", (venta_id,))
        for linea in _lineas(con, venta_id):
            _mover(con, linea["producto_id"], "cancelacion", linea["cantidad"], venta_id, usuario["id"])
    return {"id": venta_id, "total": pesos(venta["total"]), "metodo": venta["metodo"],
            "cliente": venta["cliente"]}
