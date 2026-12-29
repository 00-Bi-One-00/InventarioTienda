"""Arranque del programa instalado en Windows: prepara los datos, abre el
navegador y sirve las pantallas en esta computadora."""
import os
import socket
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from app import db, equipos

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


def abrir_navegador():
    for _ in range(60):
        try:
            socket.create_connection(("127.0.0.1", PUERTO), timeout=1).close()
            webbrowser.open(DIRECCION)
            return
        except OSError:
            time.sleep(0.5)


def main():
    con_navegador = not os.environ.get("TIENDA_SIN_NAVEGADOR")
    if ya_esta_abierto():
        if con_navegador:
            webbrowser.open(DIRECCION)
        return
    preparar_datos()
    from app.main import app  # después de preparar los datos
    print("Control de la tienda está funcionando.")
    print(f"Si no se abrió solo, entra a {DIRECCION}")
    print("No cierres esta ventana: al cerrarla se apaga el programa. Puedes minimizarla.")
    if con_navegador:
        threading.Thread(target=abrir_navegador, daemon=True).start()
    con = db.conectar()
    app.state.en_red = equipos.red_activa(con)
    con.close()
    # Solo se abre a la red si el dueño lo activó en Ajustes.
    anfitrion = "0.0.0.0" if app.state.en_red else "127.0.0.1"
    # Sin proxy_headers nadie puede fingir que es esta computadora.
    uvicorn.run(app, host=anfitrion, port=PUERTO, log_level="warning", proxy_headers=False)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"No se pudo abrir el programa: {error}")
        input("Presiona Enter para cerrar.")
        raise
