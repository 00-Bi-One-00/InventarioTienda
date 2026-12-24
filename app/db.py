"""Conexión y creación de la base de datos."""
import hashlib
import os
import sqlite3
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
RUTA_BD = RAIZ / "datos" / "tienda.db"
RUTA_ESQUEMA = Path(__file__).resolve().parent / "schema.sql"


def conectar(ruta=RUTA_BD):
    # FastAPI puede abrir y usar la conexión en hilos distintos de la misma petición.
    con = sqlite3.connect(ruta, timeout=10, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    # WAL permite que la PC y el All-in-One lean mientras otro escribe.
    con.execute("PRAGMA journal_mode = WAL")
    return con


def crear_esquema(con):
    con.executescript(RUTA_ESQUEMA.read_text(encoding="utf-8"))


def cifrar_pin(pin, sal=None):
    """Devuelve (hash, sal). El PIN nunca se guarda tal cual."""
    sal = sal or os.urandom(16)
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), sal, 200_000), sal
