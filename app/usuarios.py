"""Cuenta del dueño en el primer arranque y administración de usuarios."""
import sqlite3

from fastapi import HTTPException

from . import cargar_datos, db, tienda_datos


def _nombre(texto):
    nombre = " ".join(texto.split())
    if not nombre:
        raise HTTPException(422, "Escribe el nombre")
    return nombre


def falta_configurar(con):
    return con.execute("SELECT 1 FROM usuarios LIMIT 1").fetchone() is None


def configurar(con, datos):
    """Crea la primera cuenta y devuelve el código de recuperación.

    Solo funciona mientras no exista ningún usuario."""
    nombre = _nombre(datos.nombre)
    con.execute("BEGIN IMMEDIATE")
    try:
        if not falta_configurar(con):
            raise HTTPException(409, "El programa ya está configurado")
        hash_, sal = db.cifrar_pin(datos.pin)
        con.execute("INSERT INTO usuarios (nombre, rol, pin_hash, pin_sal) VALUES (?, 'dueno', ?, ?)",
                    (nombre, hash_, sal))
        if datos.ejemplos:
            cargar_datos.cargar_catalogo(con)
        tienda_datos.guardar_nombre(con, datos.tienda)
        codigo = tienda_datos.nuevo_codigo(con)
    except Exception:
        con.rollback()
        raise
    con.commit()
    return codigo


def lista(con):
    filas = con.execute("SELECT id, nombre, rol, activo FROM usuarios ORDER BY activo DESC, id")
    return [{**dict(f), "activo": bool(f["activo"])} for f in filas]


def crear(con, datos):
    if datos.pin is None:
        raise HTTPException(422, "Escribe un PIN de 4 dígitos")
    hash_, sal = db.cifrar_pin(datos.pin)
    try:
        with con:
            con.execute("""INSERT INTO usuarios (nombre, rol, pin_hash, pin_sal, activo)
                           VALUES (?, ?, ?, ?, ?)""",
                        (_nombre(datos.nombre), datos.rol, hash_, sal, datos.activo))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Ya hay un usuario con ese nombre") from None
    return lista(con)


def editar(con, usuario_id, datos):
    """Cambia nombre, rol, alta o baja y, si se indica, el PIN. No se borra a nadie:
    sus ventas siguen guardadas a su nombre."""
    nombre = _nombre(datos.nombre)
    nuevo_pin = db.cifrar_pin(datos.pin) if datos.pin else None
    con.execute("BEGIN IMMEDIATE")
    try:
        cambio = con.execute("UPDATE usuarios SET nombre = ?, rol = ?, activo = ? WHERE id = ?",
                             (nombre, datos.rol, datos.activo, usuario_id))
        if not cambio.rowcount:
            raise HTTPException(404, "No existe ese usuario")
        if nuevo_pin:
            con.execute("UPDATE usuarios SET pin_hash = ?, pin_sal = ? WHERE id = ?",
                        (*nuevo_pin, usuario_id))
        if not con.execute("SELECT 1 FROM usuarios WHERE rol = 'dueno' AND activo = 1").fetchone():
            raise HTTPException(409, "Debe quedar al menos un dueño activo")
    except sqlite3.IntegrityError:
        con.rollback()
        raise HTTPException(409, "Ya hay un usuario con ese nombre") from None
    except Exception:
        con.rollback()
        raise
    con.commit()
    return lista(con)
