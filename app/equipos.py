"""Otras cajas en la red local: activarlas, vincularlas con un código y quitarlas.

La computadora principal entra sin vincularse. Cualquier otra necesita que el
dueño le dé un código, y a cambio recibe una clave que guarda en su navegador.
"""
import hashlib
import secrets
import socket
import time

from fastapi import HTTPException

MINUTOS_CODIGO = 10
MAX_INTENTOS = 5


def _huella(clave):
    return hashlib.sha256(clave.encode()).hexdigest()


def red_activa(con):
    fila = con.execute("SELECT valor FROM configuracion WHERE clave = 'red_activa'").fetchone()
    return fila is not None and fila[0] == "1"


def activar_red(con, activa):
    with con:
        con.execute("""INSERT INTO configuracion (clave, valor) VALUES ('red_activa', ?)
                       ON CONFLICT (clave) DO UPDATE SET valor = excluded.valor""",
                    ("1" if activa else "0",))


def direcciones():
    """Las direcciones de esta computadora en la red, para escribirlas en la otra caja."""
    encontradas = []
    try:
        # No envía nada: solo pregunta por cuál dirección saldría.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))
            encontradas.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        encontradas += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    return list(dict.fromkeys(d for d in encontradas if not d.startswith("127.")))


def lista(con):
    return [dict(f) for f in con.execute(
        "SELECT id, nombre, creado_en FROM equipos ORDER BY id")]


def reconoce(con, clave):
    return bool(clave) and con.execute(
        "SELECT 1 FROM equipos WHERE huella = ?", (_huella(clave),)).fetchone() is not None


def quitar(con, equipo_id):
    with con:
        if not con.execute("DELETE FROM equipos WHERE id = ?", (equipo_id,)).rowcount:
            raise HTTPException(404, "No existe ese equipo")


class Vinculacion:
    """El código vive en memoria: sirve una vez y por pocos minutos."""

    def __init__(self):
        self._codigo = None
        self._vence = 0
        self._fallos = 0

    def nuevo_codigo(self):
        self._codigo = f"{secrets.randbelow(10**6):06d}"
        self._vence = time.monotonic() + MINUTOS_CODIGO * 60
        self._fallos = 0
        return self._codigo

    def vincular(self, con, codigo, nombre):
        if self._codigo is None or time.monotonic() > self._vence:
            raise HTTPException(403, "No hay un código vigente. Genera uno en la computadora principal.")
        if not secrets.compare_digest(codigo, self._codigo):
            self._fallos += 1
            if self._fallos >= MAX_INTENTOS:
                self._codigo = None
            raise HTTPException(403, "El código no es correcto")
        self._codigo = None
        clave = secrets.token_urlsafe(32)
        with con:
            con.execute("""INSERT INTO equipos (nombre, huella, creado_en)
                           VALUES (?, ?, datetime('now', 'localtime'))""",
                        (" ".join(nombre.split()) or "Caja", _huella(clave)))
        return clave
