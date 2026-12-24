"""Corte de caja y entradas/salidas de efectivo."""
from fastapi import HTTPException

from .conversiones import a_centavos, pesos
from .ventas import caja_abierta

MOTIVOS = {
    "salida": ("Pago a proveedor", "Gasto de la tienda", "Retiro del dueño", "Otro"),
    "entrada": ("Cambio (morralla)", "Préstamo a la caja", "Otro"),
}


def _turno(con):
    turno = caja_abierta(con)
    if turno is None:
        raise HTTPException(409, "La caja está cerrada")
    return turno


def movimientos(con):
    filas = con.execute(
        """SELECT m.*, u.nombre AS quien FROM movimientos_efectivo m
           JOIN usuarios u ON u.id = m.usuario_id WHERE turno_id = ? ORDER BY m.id DESC""",
        (_turno(con)["id"],)).fetchall()
    total = {tipo: sum(f["monto"] for f in filas if f["tipo"] == tipo) for tipo in MOTIVOS}
    return {
        "entradas": pesos(total["entrada"]),
        "salidas": pesos(total["salida"]),
        "movimientos": [{
            "fecha": f["fecha"], "tipo": f["tipo"], "monto": pesos(f["monto"]), "quien": f["quien"],
            "concepto": f["motivo"] + (f" · {f['nota']}" if f["nota"] else ""),
        } for f in filas],
    }


def mover(con, datos, usuario):
    if datos.motivo not in MOTIVOS[datos.tipo]:
        raise HTTPException(422, "Elige un motivo de la lista")
    with con:
        con.execute(
            """INSERT INTO movimientos_efectivo (turno_id, usuario_id, tipo, monto, motivo, nota)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (_turno(con)["id"], usuario["id"], datos.tipo, a_centavos(datos.monto), datos.motivo,
             " ".join(datos.nota.split()) or None))
    return movimientos(con)


def corte(con):
    """Todo lo del turno abierto. Las cantidades van como texto, igual que el resto de la API."""
    turno = _turno(con)
    cifras = con.execute("SELECT * FROM v_corte WHERE turno_id = ?", (turno["id"],)).fetchone()
    abrio = con.execute("SELECT nombre FROM usuarios WHERE id = ?",
                        (turno["usuario_id"],)).fetchone()[0]

    metodos = ("efectivo", "tarjeta", "fiado")
    cajeros, totales, cuantas = {}, dict.fromkeys(metodos, 0), dict.fromkeys(metodos, 0)
    for f in con.execute(
            """SELECT COALESCE(u.nombre, 'Venta rápida (sin PIN)') AS cajero, v.metodo,
                      COUNT(*) AS tickets, SUM(v.total) AS total
               FROM ventas v LEFT JOIN usuarios u ON u.id = v.usuario_id
               WHERE v.turno_id = ? AND v.estado = 'pagada'
               GROUP BY v.usuario_id, v.metodo ORDER BY cajero""", (turno["id"],)):
        cajero = cajeros.setdefault(f["cajero"], {"tickets": 0, **dict.fromkeys(metodos, 0)})
        cajero["tickets"] += f["tickets"]
        cajero[f["metodo"]] += f["total"]
        totales[f["metodo"]] += f["total"]
        cuantas[f["metodo"]] += f["tickets"]

    abonos = con.execute("SELECT COUNT(*) FROM abonos WHERE turno_id = ? AND metodo = 'efectivo'",
                         (turno["id"],)).fetchone()[0]
    return {
        "turno_id": turno["id"],
        "abrio": abrio,
        "abierto_en": turno["abierto_en"],
        **{clave: pesos(cifras[clave]) for clave in (
            "fondo_inicial", "ventas_efectivo", "abonos_efectivo", "entradas", "salidas",
            "devoluciones_efectivo")},
        "debe_haber": pesos(_esperado(cifras)),
        "numero_abonos": abonos,
        "metodos": {m: {"total": pesos(totales[m]), "tickets": cuantas[m]} for m in metodos},
        "total_vendido": pesos(sum(totales.values())),
        "tickets": sum(cuantas.values()),
        "cajeros": [{"nombre": nombre, "tickets": c["tickets"],
                     **{m: pesos(c[m]) for m in metodos}} for nombre, c in cajeros.items()],
    }


def _esperado(c):
    return (c["fondo_inicial"] + c["ventas_efectivo"] + c["abonos_efectivo"] + c["entradas"]
            - c["salidas"] - c["devoluciones_efectivo"])


def cerrar(con, datos):
    contado = a_centavos(datos.contado)
    # Nadie puede vender entre calcular lo esperado y cerrar.
    con.execute("BEGIN IMMEDIATE")
    try:
        turno = _turno(con)
        if turno["id"] != datos.turno_id:
            raise HTTPException(409, "Ese turno ya se cerró")
        esperado = _esperado(con.execute("SELECT * FROM v_corte WHERE turno_id = ?",
                                         (turno["id"],)).fetchone())
        con.execute(
            """UPDATE turnos SET cerrado_en = datetime('now', 'localtime'), contado = ?,
                   esperado = ?, nota = ? WHERE id = ?""",
            (contado, esperado, " ".join(datos.nota.split()) or None, turno["id"]))
    except Exception:
        con.rollback()
        raise
    con.commit()
    return {"esperado": pesos(esperado), "contado": pesos(contado),
            "diferencia": pesos(contado - esperado)}


def anteriores(con):
    filas = con.execute(
        """SELECT t.*, u.nombre AS abrio FROM turnos t JOIN usuarios u ON u.id = t.usuario_id
           WHERE cerrado_en IS NOT NULL ORDER BY t.id DESC LIMIT 30""")
    return [{
        "cerrado_en": f["cerrado_en"], "abrio": f["abrio"], "esperado": pesos(f["esperado"]),
        "contado": pesos(f["contado"]), "diferencia": pesos(f["contado"] - f["esperado"]),
        "nota": f["nota"],
    } for f in filas]
