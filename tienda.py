"""El programa que guarda los datos en la computadora principal.

Corre sin ventana y sigue encendido aunque se cierre la ventana de ventas. Si
el dueño activa o apaga el acceso por red, se reinicia solo para aplicarlo.
"""
import os
import sys
import threading
import time
import urllib.request

import uvicorn

from app import db, energia, equipos

PUERTO = 8765
DIRECCION = f"http://127.0.0.1:{PUERTO}"


def ya_esta_abierto():
    try:
        urllib.request.urlopen(DIRECCION + "/api/usuarios", timeout=2)
        return True
    except OSError:
        return False


def preparar_datos():
    """La primera vez crea la base vacía; la pantalla pide crear la cuenta del dueño."""
    if db.RUTA_BD.exists():
        return
    db.RUTA_BD.parent.mkdir(parents=True, exist_ok=True)
    # Se arma aparte y se renombra al final, para no dejar una base a medias.
    nueva = db.RUTA_BD.with_suffix(".nueva")
    nueva.unlink(missing_ok=True)
    con = db.conectar(nueva)
    db.crear_esquema(con)
    con.close()
    nueva.rename(db.RUTA_BD)


def anotar_en_archivo():
    """Sin ventana no hay dónde escribir los avisos: van a un archivo."""
    if sys.stdout is None or sys.stderr is None:
        db.RUTA_BD.parent.mkdir(parents=True, exist_ok=True)
        archivo = open(db.RUTA_BD.parent / "servidor.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = archivo


def red_activa():
    con = db.conectar()
    try:
        return equipos.red_activa(con)
    finally:
        con.close()


def vigilar_red(servidor, en_red):
    """Detiene el servidor cuando el ajuste cambia, para volver a arrancarlo."""
    while not servidor.should_exit:
        time.sleep(2)
        if red_activa() != en_red:
            servidor.should_exit = True


def main():
    anotar_en_archivo()
    if ya_esta_abierto():
        return
    preparar_datos()
    from app.main import app  # después de preparar los datos

    while True:
        en_red = app.state.en_red = red_activa()
        energia.mantener_despierta(en_red)
        # Solo se abre a la red si el dueño lo activó en Ajustes. Sin
        # proxy_headers nadie puede fingir que es esta computadora.
        servidor = uvicorn.Server(uvicorn.Config(
            app, host="0.0.0.0" if en_red else "127.0.0.1", port=PUERTO,
            log_level="warning", proxy_headers=False, timeout_graceful_shutdown=3))
        threading.Thread(target=vigilar_red, args=(servidor, en_red), daemon=True).start()
        servidor.run()
        # Si no fue por el ajuste (se apagó o falló el puerto), termina.
        if red_activa() == en_red:
            return


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import logging
        logging.getLogger("uvicorn.error").exception("No se pudo abrir el programa")
        raise
