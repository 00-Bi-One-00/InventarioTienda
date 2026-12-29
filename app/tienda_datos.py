"""Nombre de la tienda y código de recuperación del dueño."""
import hmac
import secrets
import time

from fastapi import HTTPException

from . import db

NOMBRE_INICIAL = "Control de la tienda"
# Sin letras que se confundan al copiarlo a mano (0/O, 1/I/L).
ALFABETO = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
MAX_INTENTOS = 5
BLOQUEO_SEGUNDOS = 60


def _leer(con, clave):
    fila = con.execute("SELECT valor FROM configuracion WHERE clave = ?", (clave,)).fetchone()
    return fila and fila[0]


def _guardar(con, clave, valor):
    """Sin `commit`: quien llama decide cuándo cerrar la transacción."""
    con.execute("""INSERT INTO configuracion (clave, valor) VALUES (?, ?)
                   ON CONFLICT (clave) DO UPDATE SET valor = excluded.valor""", (clave, valor))


def nombre(con):
    return _leer(con, "tienda_nombre") or NOMBRE_INICIAL


def ver(con):
    return {"nombre": nombre(con), "con_codigo": _leer(con, "recuperacion") is not None}


def guardar_nombre(con, texto):
    _guardar(con, "tienda_nombre", " ".join(texto.split()) or NOMBRE_INICIAL)


def nuevo_codigo(con):
    """Crea un código, guarda solo su huella y lo devuelve para mostrarlo una vez."""
    codigo = "".join(secrets.choice(ALFABETO) for _ in range(12))
    huella, sal = db.cifrar_pin(codigo)
    _guardar(con, "recuperacion", f"{sal.hex()}:{huella.hex()}")
    return "-".join(codigo[i:i + 4] for i in range(0, 12, 4))


class Recuperacion:
    def __init__(self):
        self._fallos = 0
        self._hasta = 0

    def cambiar_pin(self, con, codigo, usuario_id, pin):
        """Con el código correcto, pone un PIN nuevo a un dueño y entrega otro código."""
        if time.monotonic() < self._hasta:
            raise HTTPException(429, "Demasiados intentos. Espera un minuto.")
        sal, _, huella = (_leer(con, "recuperacion") or ":").partition(":")
        escrito = "".join(c for c in codigo.upper() if c.isalnum())
        if not huella or not hmac.compare_digest(
                db.cifrar_pin(escrito, bytes.fromhex(sal))[0].hex(), huella):
            self._fallos += 1
            if self._fallos >= MAX_INTENTOS:
                self._fallos, self._hasta = 0, time.monotonic() + BLOQUEO_SEGUNDOS
            raise HTTPException(403, "El código de recuperación no es correcto")
        hash_, sal_pin = db.cifrar_pin(pin)
        with con:
            cambio = con.execute("""UPDATE usuarios SET pin_hash = ?, pin_sal = ?
                                    WHERE id = ? AND rol = 'dueno' AND activo = 1""",
                                 (hash_, sal_pin, usuario_id))
            if not cambio.rowcount:
                raise HTTPException(404, "Elige una cuenta de dueño")
            nuevo = nuevo_codigo(con)
        self._fallos = 0
        return nuevo
