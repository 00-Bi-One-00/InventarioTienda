"""Productos, entradas de mercancía, ajustes de existencia y cambios de precio."""
import sqlite3
from contextlib import contextmanager

from fastapi import HTTPException

from .conversiones import a_centavos, a_milesimas, cantidad, importe, pesos


@contextmanager
def escritura(con):
    """Todo o nada, tomando el permiso de escritura desde el inicio."""
    con.execute("BEGIN IMMEDIATE")
    try:
        yield
    except Exception:
        con.rollback()
        raise
    con.commit()


def _producto(con, producto_id):
    fila = con.execute("SELECT * FROM productos WHERE id = ? AND activo = 1",
                       (producto_id,)).fetchone()
    if fila is None:
        raise HTTPException(404, "No existe ese producto")
    return fila


def _revisar_piezas(producto, milesimas):
    if producto["unidad"] == "pieza" and milesimas % 1000:
        raise HTTPException(422, f"{producto['nombre']} se cuenta por pieza completa")


def categorias(con):
    return [fila[0] for fila in con.execute("SELECT nombre FROM categorias ORDER BY nombre")]


def vendidos(con):
    """Milésimas vendidas por producto en los últimos 7 días, sin lo devuelto."""
    desde = "datetime('now', 'localtime', 'start of day', '-6 days')"
    total = dict(con.execute(
        f"""SELECT l.producto_id, SUM(l.cantidad) FROM venta_lineas l
            JOIN ventas v ON v.id = l.venta_id
            WHERE v.estado = 'pagada' AND v.fecha >= {desde}
            GROUP BY l.producto_id"""))
    for producto_id, devuelto in con.execute(
            f"""SELECT l.producto_id, SUM(d.cantidad) FROM devolucion_lineas d
                JOIN venta_lineas l ON l.id = d.venta_linea_id
                JOIN ventas v ON v.id = l.venta_id
                WHERE v.estado = 'pagada' AND v.fecha >= {desde}
                GROUP BY l.producto_id"""):
        total[producto_id] -= devuelto
    return total


def lista(con):
    """Los productos, de lo más urgente a lo que sobra."""
    semana = vendidos(con)
    filas = con.execute(
        """SELECT i.*, p.codigo_barras, p.codigo_corto, p.costo, p.precio_cambiante
           FROM v_inventario i JOIN productos p ON p.id = i.id
           ORDER BY CASE i.estado WHEN 'Agotado' THEN 0 WHEN 'Crítico' THEN 1
                                  WHEN 'Bajo' THEN 2 ELSE 3 END, i.nombre""")
    return [{
        "id": f["id"], "nombre": f["nombre"], "categoria": f["categoria"], "unidad": f["unidad"],
        "codigo_barras": f["codigo_barras"], "codigo_corto": f["codigo_corto"],
        "precio": pesos(f["precio"]), "costo": pesos(f["costo"]),
        "existencia": cantidad(f["existencia"]), "minimo": cantidad(f["minimo"]),
        "estado": f["estado"], "vendidos": cantidad(semana.get(f["id"], 0)),
        "precio_cambiante": bool(f["precio_cambiante"]),
    } for f in filas]


def ficha(con, producto_id):
    """Todo lo que se puede editar de un producto."""
    p = _producto(con, producto_id)
    categoria = con.execute("SELECT nombre FROM categorias WHERE id = ?",
                            (p["categoria_id"],)).fetchone()[0]
    return {
        "id": p["id"], "nombre": p["nombre"], "categoria": categoria, "unidad": p["unidad"],
        "codigo_barras": p["codigo_barras"], "codigo_corto": p["codigo_corto"],
        "precio": pesos(p["precio"]), "costo": pesos(p["costo"]),
        "minimo": cantidad(p["minimo"]), "existencia": cantidad(p["existencia"]),
        "precio_cambiante": bool(p["precio_cambiante"]),
        "presentaciones": [
            {"nombre": f["nombre"], "cantidad": cantidad(f["cantidad"]), "costo": pesos(f["costo"])}
            for f in con.execute(
                "SELECT * FROM presentaciones WHERE producto_id = ? ORDER BY cantidad", (p["id"],))],
        "mayoreo": [
            {"desde": cantidad(f["desde"]), "precio": pesos(f["precio"])}
            for f in con.execute(
                "SELECT * FROM precios_mayoreo WHERE producto_id = ? ORDER BY desde", (p["id"],))],
    }


def _anotar_precio(con, producto, nuevo, usuario):
    if nuevo == producto["precio"]:
        return
    con.execute("UPDATE productos SET precio = ? WHERE id = ?", (nuevo, producto["id"]))
    con.execute("""INSERT INTO historial_precios (producto_id, anterior, nuevo, usuario_id)
                   VALUES (?, ?, ?, ?)""", (producto["id"], producto["precio"], nuevo, usuario["id"]))


def guardar_producto(con, datos, usuario, producto_id=None):
    """Da de alta o actualiza un producto con sus presentaciones y precios de mayoreo."""
    nombre = " ".join(datos.nombre.split())
    categoria = " ".join(datos.categoria.split())
    if not nombre or not categoria:
        raise HTTPException(422, "Escribe el nombre y la categoría")
    campos = {
        "nombre": nombre, "unidad": datos.unidad,
        "codigo_barras": datos.codigo_barras.strip() or None,
        "codigo_corto": datos.codigo_corto.strip() or None,
        "costo": a_centavos(datos.costo), "minimo": a_milesimas(datos.minimo),
        "precio_cambiante": int(datos.precio_cambiante),
    }
    precio = a_centavos(datos.precio)
    presentaciones = [(" ".join(p.nombre.split()), a_milesimas(p.cantidad), a_centavos(p.costo))
                      for p in datos.presentaciones]
    niveles = [(a_milesimas(n.desde), a_centavos(n.precio)) for n in datos.mayoreo]
    if len({p[0] for p in presentaciones}) != len(presentaciones):
        raise HTTPException(422, "Hay dos presentaciones con el mismo nombre")
    if len({n[0] for n in niveles}) != len(niveles):
        raise HTTPException(422, "Hay dos niveles de mayoreo con la misma cantidad")

    try:
        with escritura(con):
            for campo, texto in (("codigo_barras", "código de barras"),
                                 ("codigo_corto", "código corto"), ("nombre", "nombre")):
                otro = con.execute(
                    f"SELECT nombre, activo FROM productos WHERE {campo} = ? AND id IS NOT ?",
                    (campos[campo], producto_id)).fetchone()
                if otro:
                    baja = "" if otro["activo"] else " (dado de baja)"
                    raise HTTPException(409, f"Ese {texto} ya lo usa {otro['nombre']}{baja}")
            con.execute("INSERT OR IGNORE INTO categorias (nombre) VALUES (?)", (categoria,))
            campos["categoria_id"] = con.execute(
                "SELECT id FROM categorias WHERE nombre = ?", (categoria,)).fetchone()[0]
            columnas = list(campos)
            if producto_id is None:
                producto_id = con.execute(
                    f"""INSERT INTO productos (precio, {", ".join(columnas)})
                        VALUES (?, {", ".join("?" * len(columnas))})""",
                    (precio, *campos.values())).lastrowid
            else:
                anterior = _producto(con, producto_id)
                con.execute(
                    f"UPDATE productos SET {', '.join(c + ' = ?' for c in columnas)} WHERE id = ?",
                    (*campos.values(), producto_id))
                _anotar_precio(con, anterior, precio, usuario)
            con.execute("DELETE FROM presentaciones WHERE producto_id = ?", (producto_id,))
            con.executemany(
                """INSERT INTO presentaciones (producto_id, nombre, cantidad, costo)
                   VALUES (?, ?, ?, ?)""", [(producto_id, *p) for p in presentaciones])
            con.execute("DELETE FROM precios_mayoreo WHERE producto_id = ?", (producto_id,))
            con.executemany("INSERT INTO precios_mayoreo VALUES (?, ?, ?)",
                            [(producto_id, *n) for n in niveles])
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Revisa los datos: hay un valor repetido o no permitido")
    return ficha(con, producto_id)


def dar_de_baja(con, producto_id):
    """No se borra: sus ventas anteriores siguen existiendo."""
    with escritura(con):
        _producto(con, producto_id)
        con.execute("""UPDATE productos SET activo = 0, codigo_barras = NULL, codigo_corto = NULL
                       WHERE id = ?""", (producto_id,))


def registrar_entrada(con, datos, usuario):
    with escritura(con):
        entrada_id = con.execute(
            "INSERT INTO entradas (proveedor, estado, usuario_id) VALUES (?, 'guardada', ?)",
            (" ".join(datos.proveedor.split()) or None, usuario["id"])).lastrowid
        total = 0
        for linea in datos.lineas:
            producto = _producto(con, linea.producto_id)
            milesimas = a_milesimas(linea.cantidad)
            _revisar_piezas(producto, milesimas)
            costo = a_centavos(linea.costo)
            costo_total = importe(costo, milesimas)
            total += costo_total
            con.execute("""INSERT INTO entrada_lineas (entrada_id, producto_id, cantidad, costo_total)
                           VALUES (?, ?, ?, ?)""", (entrada_id, producto["id"], milesimas, costo_total))
            con.execute(
                """INSERT INTO movimientos_inventario (producto_id, tipo, cantidad, referencia, usuario_id)
                   VALUES (?, 'entrada', ?, ?, ?)""", (producto["id"], milesimas, entrada_id, usuario["id"]))
            con.execute("UPDATE productos SET costo = ? WHERE id = ?", (costo, producto["id"]))
            if linea.precio is not None and a_centavos(linea.precio) != producto["precio"]:
                if usuario["rol"] != "dueno":
                    raise HTTPException(403, "Solo el dueño puede cambiar precios")
                _anotar_precio(con, producto, a_centavos(linea.precio), usuario)
    return {"id": entrada_id, "productos": len(datos.lineas), "costo_total": pesos(total)}


def ajustar(con, datos, usuario):
    """'merma' resta lo que se perdió; 'ajuste' deja la existencia en lo que se contó."""
    with escritura(con):
        producto = _producto(con, datos.producto_id)
        milesimas = a_milesimas(datos.cantidad)
        _revisar_piezas(producto, milesimas)
        if datos.tipo == "merma":
            if milesimas == 0:
                raise HTTPException(422, "Escribe cuánto se perdió")
            cambio = -milesimas
        else:
            cambio = milesimas - producto["existencia"]
        if cambio:
            con.execute(
                """INSERT INTO movimientos_inventario (producto_id, tipo, cantidad, usuario_id)
                   VALUES (?, ?, ?, ?)""", (producto["id"], datos.tipo, cambio, usuario["id"]))
    return ficha(con, producto["id"])


def cambiar_precios(con, datos, usuario):
    with escritura(con):
        for cambio in datos.cambios:
            _anotar_precio(con, _producto(con, cambio.producto_id), a_centavos(cambio.precio), usuario)
    return {"guardados": len(datos.cambios)}


def historial(con, producto_id):
    filas = con.execute(
        """SELECT h.*, u.nombre AS quien FROM historial_precios h
           LEFT JOIN usuarios u ON u.id = h.usuario_id
           WHERE producto_id = ? ORDER BY h.id DESC LIMIT 12""", (producto_id,))
    return [{"fecha": f["fecha"], "anterior": pesos(f["anterior"]), "precio": pesos(f["nuevo"]),
             "quien": f["quien"]} for f in filas]
