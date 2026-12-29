"""Conexión y creación de la base de datos."""
import hashlib
import os
import sqlite3
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _carpeta_datos():
    """Instalado en Windows, los datos van aparte del programa, para que
    actualizar o desinstalar no los toque."""
    if os.environ.get("TIENDA_DATOS"):
        return Path(os.environ["TIENDA_DATOS"])
    if getattr(sys, "frozen", False):
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "TiendaInventario"
    return RAIZ / "datos"


RUTA_BD = _carpeta_datos() / "tienda.db"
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


def actualizar_esquema(con):
    """Agrega a una base ya existente lo nuevo, sin borrar sus datos."""
    columnas = {fila["name"] for fila in con.execute("PRAGMA table_info(clientes)")}
    for nombre, tipo in (("creado_por", "INTEGER REFERENCES usuarios(id)"), ("creado_en", "TEXT")):
        if nombre not in columnas:
            con.execute(f"ALTER TABLE clientes ADD COLUMN {nombre} {tipo}")
    con.execute("""CREATE TABLE IF NOT EXISTS notas (
    id         INTEGER PRIMARY KEY,
    texto      TEXT NOT NULL,
    creado_por INTEGER NOT NULL REFERENCES usuarios(id),
    creado_en  TEXT NOT NULL,
    hecha_en   TEXT
)""")
    con.execute("""CREATE TABLE IF NOT EXISTS equipos (
    id        INTEGER PRIMARY KEY,
    nombre    TEXT NOT NULL,
    huella    TEXT NOT NULL UNIQUE,
    creado_en TEXT NOT NULL
)""")
    # Las bases anteriores limitaban a 5 usuarios.
    con.execute("DROP TRIGGER IF EXISTS usuarios_maximo_alta")
    con.execute("DROP TRIGGER IF EXISTS usuarios_maximo_cambio")
    con.commit()
