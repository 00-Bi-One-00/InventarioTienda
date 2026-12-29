"""Respaldo diario de la base de datos y recuperación.

Siempre se guarda una copia en la carpeta `respaldos` junto a la base de datos y,
si se indica, otra en una memoria USB y otra en una carpeta de Google Drive.
"""
import json
import logging
import os
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import HTTPException

from . import db

NOMBRE = re.compile(r"tienda-(\d{4}-\d{2}-\d{2}_\d{6})\.db")
FORMATO = "%Y-%m-%d_%H%M%S"
EXTRAS = {"usb": "Memoria USB", "nube": "Google Drive"}
registro = logging.getLogger("uvicorn.error")


def _ruta(con):
    """El archivo de la base de datos que usa esta conexión."""
    return Path(con.execute("PRAGMA database_list").fetchone()["file"])


def ajustes(con):
    datos = dict(con.execute(
        "SELECT clave, valor FROM configuracion WHERE clave LIKE 'respaldo_%'").fetchall())
    return {
        "hora": int(datos.get("respaldo_hora", 23)), "dias": int(datos.get("respaldo_dias", 30)),
        "usb": datos.get("respaldo_usb", ""), "nube": datos.get("respaldo_nube", ""),
        "ultimo": datos.get("respaldo_ultimo"),
        "resultado": json.loads(datos.get("respaldo_resultado", "{}")),
    }


def _guardar(con, **valores):
    with con:
        for clave, valor in valores.items():
            con.execute("""INSERT INTO configuracion (clave, valor) VALUES (?, ?)
                           ON CONFLICT (clave) DO UPDATE SET valor = excluded.valor""",
                        (f"respaldo_{clave}", str(valor)))


def carpetas(con):
    """Nombre y carpeta de cada destino configurado."""
    actual = ajustes(con)
    destinos = {"Esta computadora": _ruta(con).parent / "respaldos"}
    for clave, nombre in EXTRAS.items():
        if actual[clave]:
            destinos[nombre] = Path(actual[clave])
    return destinos


def configurar(con, hora, dias, usb, nube):
    elegidas = {"usb": usb.strip(), "nube": nube.strip()}
    for clave, carpeta in elegidas.items():
        if carpeta and not (Path(carpeta).is_absolute() and Path(carpeta).is_dir()):
            raise HTTPException(400, f"{EXTRAS[clave]}: esa carpeta no existe. Revisa la ruta.")
    _guardar(con, hora=hora, dias=dias, **elegidas)
    return ver(con)


def _copiar(con, archivo):
    """Copia completa y segura, aunque se esté vendiendo en ese momento."""
    provisional = archivo.with_suffix(".tmp")
    copia = sqlite3.connect(provisional)
    try:
        con.backup(copia)
        # La clave del bot no viaja en la copia: la memoria USB se puede perder.
        copia.execute("PRAGMA secure_delete = ON")
        copia.execute("DELETE FROM configuracion WHERE clave LIKE 'telegram_%'")
        copia.commit()
        # Un solo archivo, sin auxiliares, para poder moverlo a otra computadora.
        copia.execute("PRAGMA journal_mode = DELETE")
    finally:
        copia.close()
    os.replace(provisional, archivo)


def _depurar(carpeta, dias, ahora):
    """Quita las copias viejas. Solo toca archivos con nombre de respaldo."""
    viejas = sorted(a for a in carpeta.iterdir() if NOMBRE.fullmatch(a.name))[:-1]
    for archivo in viejas:
        fecha = datetime.strptime(NOMBRE.fullmatch(archivo.name)[1], FORMATO)
        if ahora - fecha > timedelta(days=dias):
            archivo.unlink()


def respaldar(con, ahora=None):
    ahora = ahora or datetime.now()
    nombre = f"tienda-{ahora:{FORMATO}}.db"
    dias = ajustes(con)["dias"]
    resultado = {}
    for destino, carpeta in carpetas(con).items():
        try:
            # La carpeta propia se crea; una USB ausente no, para no fingir que se guardó.
            if destino == "Esta computadora":
                carpeta.mkdir(exist_ok=True)
            if not carpeta.is_dir():
                resultado[destino] = "No está conectada"
                continue
            _copiar(con, carpeta / nombre)
            _depurar(carpeta, dias, ahora)
            resultado[destino] = "Correcto"
        except (OSError, sqlite3.Error) as error:
            registro.warning("Respaldo en %s: %s", destino, error)
            resultado[destino] = "No se pudo guardar"
    if resultado["Esta computadora"] == "Correcto":
        _guardar(con, ultimo=ahora.isoformat(timespec="seconds"))
    _guardar(con, resultado=json.dumps(resultado, ensure_ascii=False))
    return ver(con)


def copias(con):
    """Los respaldos que hay ahora mismo en las carpetas, del más nuevo al más viejo."""
    encontradas = {}
    for destino, carpeta in carpetas(con).items():
        try:
            archivos = list(carpeta.iterdir()) if carpeta.is_dir() else []
            for archivo in archivos:
                marca = NOMBRE.fullmatch(archivo.name)
                if marca:
                    copia = encontradas.setdefault(archivo.name, {
                        "nombre": archivo.name, "donde": [], "bytes": archivo.stat().st_size,
                        "fecha": datetime.strptime(marca[1], FORMATO).isoformat()})
                    copia["donde"].append(destino)
        except OSError as error:
            registro.warning("No se pudo leer %s: %s", destino, error)
    return sorted(encontradas.values(), key=lambda c: c["nombre"], reverse=True)


def ver(con):
    return {**ajustes(con), "copias": copias(con)}


def _revisar(archivo):
    """Se abre solo para leer y se comprueba que sea una base sana de la tienda."""
    try:
        origen = sqlite3.connect(f"{archivo.as_uri()}?mode=ro", uri=True)
        sano = origen.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        origen.execute("SELECT COUNT(*) FROM productos, ventas, usuarios LIMIT 1")
    except sqlite3.Error:
        raise HTTPException(409, "Ese respaldo está dañado. Elige otro.") from None
    if not sano:
        raise HTTPException(409, "Ese respaldo está dañado. Elige otro.")
    return origen


def restaurar(con, nombre):
    """Regresa la información al respaldo elegido, guardando antes lo actual."""
    archivo = next((carpeta / nombre for carpeta in carpetas(con).values()
                    if NOMBRE.fullmatch(nombre) and (carpeta / nombre).is_file()), None)
    if archivo is None:
        raise HTTPException(404, "No se encontró ese respaldo")
    origen = _revisar(archivo)
    try:
        propia = _ruta(con).parent / "respaldos"
        propia.mkdir(exist_ok=True)
        _copiar(con, propia / f"antes-de-restaurar-{datetime.now():{FORMATO}}.db")
        # Los ajustes de hoy (carpetas, Telegram, red y equipos) se conservan, para
        # que un respaldo viejo no vuelva a dar acceso a una caja que se quitó.
        actuales = [tuple(f) for f in con.execute("SELECT clave, valor FROM configuracion")]
        cajas = []
        if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'equipos'").fetchone():
            cajas = [tuple(f) for f in con.execute("SELECT id, nombre, huella, creado_en FROM equipos")]
        origen.backup(con)
    finally:
        origen.close()
    con.execute("PRAGMA journal_mode = WAL")
    db.actualizar_esquema(con)
    with con:
        con.execute("DELETE FROM equipos")
        con.executemany("INSERT INTO equipos (id, nombre, huella, creado_en) VALUES (?, ?, ?, ?)", cajas)
        con.execute("DELETE FROM configuracion")
        con.executemany("INSERT INTO configuracion (clave, valor) VALUES (?, ?)", actuales)
    return ver(con)


def toca_respaldar(ahora, hora, ultimo):
    """True si ya pasó la hora elegida y desde entonces no hay respaldo."""
    momento = ahora.replace(hour=hora, minute=0, second=0, microsecond=0)
    if momento > ahora:
        momento -= timedelta(days=1)
    return ultimo is None or datetime.fromisoformat(ultimo) < momento


def revisar(ruta_bd, ahora=None):
    """Lo que el programa ejecuta cada minuto."""
    ahora = ahora or datetime.now()
    if not ruta_bd.exists():
        return False
    con = db.conectar(ruta_bd)
    try:
        actual = ajustes(con)
        if not toca_respaldar(ahora, actual["hora"], actual["ultimo"]):
            return False
        respaldar(con, ahora)
        return True
    finally:
        con.close()
