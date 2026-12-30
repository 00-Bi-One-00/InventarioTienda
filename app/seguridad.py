"""Sesiones por PIN.

Las sesiones viven en memoria: si se reinicia el programa, se vuelve a pedir el PIN.
"""
import hmac
import secrets
import time

from fastapi import HTTPException

from . import db

MAX_INTENTOS = 5
BLOQUEO_SEGUNDOS = 60
BLOQUEO_MAXIMO = 3600


class Sesiones:
    def __init__(self):
        self._tokens = {}    # token -> id de usuario
        self._fallos = {}    # id de usuario -> (intentos, bloqueado_hasta, bloqueos)

    def entrar(self, con, usuario_id, pin):
        intentos, hasta, bloqueos = self._fallos.get(usuario_id, (0, 0, 0))
        if time.monotonic() < hasta:
            minutos = int((hasta - time.monotonic()) // 60) + 1
            raise HTTPException(429, f"Demasiados intentos. Espera {minutos} min.")

        usuario = con.execute("SELECT * FROM usuarios WHERE id = ? AND activo = 1",
                              (usuario_id,)).fetchone()
        correcto = usuario is not None and hmac.compare_digest(
            db.cifrar_pin(pin, usuario["pin_sal"])[0], usuario["pin_hash"])
        if not correcto:
            intentos += 1
            if intentos >= MAX_INTENTOS:
                # Cada bloqueo seguido dura el doble: 1, 2, 4... hasta una hora.
                espera = min(BLOQUEO_SEGUNDOS * 2 ** bloqueos, BLOQUEO_MAXIMO)
                self._fallos[usuario_id] = (0, time.monotonic() + espera, min(bloqueos + 1, 10))
            else:
                self._fallos[usuario_id] = (intentos, 0, bloqueos)
            raise HTTPException(401, "PIN incorrecto")

        self._fallos.pop(usuario_id, None)
        token = secrets.token_urlsafe(32)
        self._tokens[token] = usuario_id
        return token, usuario

    def usuario(self, con, token):
        usuario = con.execute("SELECT * FROM usuarios WHERE id = ? AND activo = 1",
                              (self._tokens.get(token),)).fetchone()
        if usuario is None:
            raise HTTPException(401, "La sesión no es válida. Vuelve a entrar con tu PIN.")
        return usuario

    def cerrar_de(self, usuario_id, menos=None):
        """Cierra las sesiones de un usuario, por ejemplo al cambiarle el PIN."""
        for token in [t for t, u in self._tokens.items() if u == usuario_id and t != menos]:
            del self._tokens[token]

    def desbloquear(self, usuario_id):
        self._fallos.pop(usuario_id, None)

    def salir(self, token):
        self._tokens.pop(token, None)
