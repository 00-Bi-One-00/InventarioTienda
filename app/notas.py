"""Notas y pendientes de la familia; las pendientes van al final de la lista de compras."""
from fastapi import HTTPException


def pendientes(con):
    filas = con.execute(
        """SELECT n.id, n.texto, u.nombre AS por, n.creado_en AS fecha
           FROM notas n JOIN usuarios u ON u.id = n.creado_por
           WHERE n.hecha_en IS NULL ORDER BY n.id""")
    return [dict(f) for f in filas]


def ver(con):
    hechas = con.execute(
        "SELECT id, texto FROM notas WHERE hecha_en IS NOT NULL ORDER BY hecha_en DESC, id DESC LIMIT 5")
    return {"pendientes": pendientes(con), "hechas": [dict(f) for f in hechas]}


def agregar(con, texto, usuario):
    texto = " ".join(texto.split())
    if not texto:
        raise HTTPException(422, "Escribe la nota")
    with con:
        con.execute("""INSERT INTO notas (texto, creado_por, creado_en)
                       VALUES (?, ?, datetime('now', 'localtime'))""", (texto, usuario["id"]))
    return ver(con)


def marcar(con, nota_id, hecha):
    """No se borran: una nota marcada por error se puede regresar."""
    with con:
        cambio = con.execute(
            """UPDATE notas SET hecha_en = CASE WHEN ? THEN datetime('now', 'localtime') END
               WHERE id = ?""", (hecha, nota_id))
    if not cambio.rowcount:
        raise HTTPException(404, "No existe esa nota")
    return ver(con)
