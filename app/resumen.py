"""Resumen de la semana: ventas, lo más vendido y la lista de compras.

"La semana" son los últimos 7 días contando hoy. El texto de la lista es el mismo
que se enviará por Telegram.
"""
from datetime import date, timedelta

from . import inventario, notas, tienda_datos
from .conversiones import cantidad, importe, pesos

URGENCIA = {"Agotado": "Urgente", "Crítico": "Alta", "Bajo": "Media"}


def _totales(con, desde, hasta):
    """Dinero y tickets entre dos fechas (sin incluir `hasta`), ya sin lo devuelto."""
    rango = (desde.isoformat(), hasta.isoformat())
    tickets, total = con.execute(
        """SELECT COUNT(*), COALESCE(SUM(total), 0) FROM ventas
           WHERE estado = 'pagada' AND fecha >= ? AND fecha < ?""", rango).fetchone()
    devuelto = con.execute(
        "SELECT COALESCE(SUM(total), 0) FROM devoluciones WHERE fecha >= ? AND fecha < ?",
        rango).fetchone()[0]
    return tickets, total - devuelto


def _sugerencia(con, producto_id, unidad, falta, costo):
    """Cuánto comprar (texto) y cuánto costaría. `falta` viene en milésimas."""
    # Se redondea hacia arriba a piezas o kilos completos, y por lo menos uno.
    falta = max(1000, -(-falta // 1000) * 1000)
    cajas = con.execute(
        """SELECT nombre, cantidad, costo FROM presentaciones
           WHERE producto_id = ? AND cantidad > 1000 ORDER BY cantidad""", (producto_id,)).fetchall()
    if cajas:
        # La presentación más grande que no pasa de lo que falta; si todas pasan, la menor.
        caja = ([c for c in cajas if c["cantidad"] <= falta] or cajas[:1])[-1]
        veces = -(-falta // caja["cantidad"])
        piezas = cantidad(veces * caja["cantidad"])
        return f"{veces} × {caja['nombre'].lower()} ({piezas})", veces * caja["costo"]
    sufijo = " kg" if unidad == "kg" else ""
    return cantidad(falta) + sufijo, importe(costo, falta)


def lista_compras(con, vendidos):
    productos = con.execute(
        """SELECT i.*, p.costo FROM v_inventario i JOIN productos p ON p.id = i.id
           WHERE i.estado != 'Suficiente'""").fetchall()
    orden = list(URGENCIA)
    filas = []
    for p in sorted(productos, key=lambda p: (orden.index(p["estado"]),
                                              -vendidos.get(p["id"], 0), p["nombre"])):
        semana = max(0, vendidos.get(p["id"], 0))
        falta = max(0, p["minimo"] - p["existencia"]) + semana
        comprar, costo = _sugerencia(con, p["id"], p["unidad"], falta, p["costo"])
        filas.append({
            "nombre": p["nombre"], "unidad": p["unidad"], "urgencia": URGENCIA[p["estado"]],
            "quedan": cantidad(p["existencia"]), "minimo": cantidad(p["minimo"]),
            "vendidos": cantidad(semana), "comprar": comprar, "costo": costo,
        })
    return filas


def mensaje(filas, hoy, pendientes=(), tienda=None):
    """El texto de la lista, para el próximo sábado."""
    sabado = hoy + timedelta(days=(5 - hoy.weekday()) % 7)
    partes = [f"Lista de compras - sábado {sabado:%d/%m}"]
    if tienda and tienda != tienda_datos.NOMBRE_INICIAL:
        partes.insert(0, tienda)
    if not filas:
        partes.append("No hace falta comprar nada.")
    for urgencia, titulo in (("Urgente", "URGENTE (agotado)"), ("Alta", "ALTA (quedan muy pocos)"),
                             ("Media", "MEDIA (bajo el mínimo)")):
        grupo = [f for f in filas if f["urgencia"] == urgencia]
        if grupo:
            partes.append(titulo)
        for f in grupo:
            sufijo = " kg" if f["unidad"] == "kg" else ""
            partes.append(f"- {f['nombre']}: quedan {f['quedan']}{sufijo}, comprar {f['comprar']}")
    if filas:
        partes.append(f"Costo estimado: ${pesos(sum(f['costo'] for f in filas))}")
    if pendientes:
        partes.append("NOTAS")
        partes += [f"- {n['texto']}" for n in pendientes]
    return "\n".join(partes)


def semana(con, hoy=None):
    hoy = hoy or date.fromisoformat(con.execute("SELECT date('now', 'localtime')").fetchone()[0])
    desde, hasta = hoy - timedelta(days=6), hoy + timedelta(days=1)
    tickets, total = _totales(con, desde, hasta)
    _, anterior = _totales(con, desde - timedelta(days=7), desde)
    vendidos = inventario.vendidos(con)
    filas = lista_compras(con, vendidos)
    pendientes = notas.pendientes(con)
    nombres = {f["id"]: (f["nombre"], f["unidad"])
               for f in con.execute("SELECT id, nombre, unidad FROM productos")}
    top = sorted((v for v in vendidos.items() if v[1] > 0), key=lambda v: -v[1])[:6]
    return {
        "desde": desde.isoformat(),
        "hasta": hoy.isoformat(),
        "total": pesos(total),
        "tickets": tickets,
        "promedio": pesos(total // tickets if tickets else 0),
        # Sin ventas la semana anterior no hay contra qué comparar.
        "cambio": round(100 * (total - anterior) / anterior) if anterior > 0 else None,
        "urgentes": sum(f["urgencia"] == "Urgente" for f in filas),
        "costo_estimado": pesos(sum(f["costo"] for f in filas)),
        "compras": [{**f, "costo": pesos(f["costo"])} for f in filas],
        "mas_vendidos": [{"nombre": nombres[i][0], "unidad": nombres[i][1], "cantidad": cantidad(c)}
                         for i, c in top],
        "notas": [n["texto"] for n in pendientes],
        "mensaje": mensaje(filas, hoy, pendientes, tienda_datos.nombre(con)),
    }
