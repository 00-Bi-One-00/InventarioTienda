"""Aviso por Telegram: conectar el bot, enviar la lista y el envío del viernes.

La clave del bot se guarda solo en la base de datos de esta computadora
(tabla `configuracion`) y nunca se devuelve a las pantallas.
"""
import json
import logging
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta

from fastapi import HTTPException

from . import db, resumen

URL = "https://api.telegram.org"
CLAVE_VALIDA = re.compile(r"\d+:[A-Za-z0-9_-]{30,}")
# Si la computadora estaba apagada el viernes a las 6 pm, todavía se envía
# al encenderla, hasta el sábado a mediodía.
MARGEN = timedelta(hours=18)
registro = logging.getLogger("uvicorn.error")


def llamar(clave, metodo, datos=None):
    """Una llamada a la API de Telegram. Los errores nunca incluyen la clave."""
    pedido = urllib.request.Request(
        f"{URL}/bot{clave}/{metodo}", data=json.dumps(datos or {}).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=15) as respuesta:
            return json.load(respuesta)["result"]
    except urllib.error.HTTPError as error:
        if error.code in (401, 404):
            raise HTTPException(400, "Telegram no reconoce la clave del bot") from None
        raise HTTPException(502, f"Telegram rechazó el envío (error {error.code})") from None
    except (OSError, ValueError, KeyError):
        raise HTTPException(502, "No se pudo conectar con Telegram. Revisa el internet.") from None


def _leer(con):
    return dict(con.execute(
        "SELECT clave, valor FROM configuracion WHERE clave LIKE 'telegram_%'").fetchall())


def _guardar(con, **valores):
    with con:
        for clave, valor in valores.items():
            con.execute("""INSERT INTO configuracion (clave, valor) VALUES (?, ?)
                           ON CONFLICT (clave) DO UPDATE SET valor = excluded.valor""",
                        (f"telegram_{clave}", str(valor)))


def _clave(con):
    clave = _leer(con).get("telegram_token")
    if not clave:
        raise HTTPException(409, "Primero guarda la clave del bot")
    return clave


def estado(con):
    datos = _leer(con)
    return {"bot": datos.get("telegram_bot"), "chat": datos.get("telegram_chat_nombre"),
            "ultimo": datos.get("telegram_ultimo")}


def olvidar(con):
    with con:
        con.execute("DELETE FROM configuracion WHERE clave LIKE 'telegram_%'")


def guardar_clave(con, clave):
    clave = clave.strip()
    if not CLAVE_VALIDA.fullmatch(clave):
        raise HTTPException(400, "Esa no parece la clave completa que entrega BotFather")
    bot = llamar(clave, "getMe")
    olvidar(con)  # Con otro bot hay que volver a elegir el chat.
    _guardar(con, token=clave, bot=bot["username"])
    return estado(con)


def chats(con):
    """Los chats y grupos que le han escrito al bot en las últimas 24 horas."""
    encontrados = {}
    for novedad in llamar(_clave(con), "getUpdates"):
        for tipo in ("message", "my_chat_member", "channel_post"):
            chat = novedad.get(tipo, {}).get("chat")
            if chat:
                nombre = chat.get("title") or " ".join(
                    filter(None, [chat.get("first_name"), chat.get("last_name")]))
                encontrados[chat["id"]] = {"id": chat["id"], "nombre": nombre or "Chat sin nombre"}
    return list(encontrados.values())


def elegir_chat(con, chat_id):
    chat = next((c for c in chats(con) if c["id"] == chat_id), None)
    if chat is None:
        raise HTTPException(404, "Ese chat ya no aparece. Escríbele al bot y búscalo otra vez.")
    llamar(_clave(con), "sendMessage", {
        "chat_id": chat_id, "text": "Listo. Aquí llegará la lista de compras de la tienda."})
    _guardar(con, chat=chat_id, chat_nombre=chat["nombre"])
    return estado(con)


def partir(texto, maximo=4096):
    """Telegram limita el largo de cada mensaje; se corta entre renglones."""
    partes = [""]
    for renglon in texto.split("\n"):
        if partes[-1] and len(partes[-1]) + 1 + len(renglon) > maximo:
            partes.append(renglon)
        else:
            partes[-1] += ("\n" if partes[-1] else "") + renglon
    return partes


def enviar(con, ahora=None):
    ahora = ahora or datetime.now()
    clave = _clave(con)
    chat = _leer(con).get("telegram_chat")
    if not chat:
        raise HTTPException(409, "Falta elegir a qué chat se envía")
    for parte in partir(resumen.semana(con, ahora.date())["mensaje"]):
        llamar(clave, "sendMessage", {"chat_id": int(chat), "text": parte})
    _guardar(con, ultimo=ahora.isoformat(timespec="seconds"))
    return estado(con)


def toca_enviar(ahora, ultimo):
    """True si ya pasó el viernes a las 6 pm y esa lista no se ha enviado."""
    viernes = (ahora - timedelta(days=(ahora.weekday() - 4) % 7)).replace(
        hour=18, minute=0, second=0, microsecond=0)
    if viernes > ahora:
        viernes -= timedelta(days=7)
    return ahora - viernes < MARGEN and (ultimo is None or datetime.fromisoformat(ultimo) < viernes)


def revisar(ruta_bd, ahora=None):
    """Lo que el programa ejecuta cada minuto. Si falla, se reintenta al siguiente."""
    ahora = ahora or datetime.now()
    if not ruta_bd.exists():
        return False
    con = db.conectar(ruta_bd)
    try:
        datos = _leer(con)
        if "telegram_chat" not in datos or not toca_enviar(ahora, datos.get("telegram_ultimo")):
            return False
        enviar(con, ahora)
        registro.info("Lista de compras enviada por Telegram")
        return True
    except HTTPException as error:
        registro.warning("Aviso por Telegram: %s", error.detail)
        return False
    finally:
        con.close()
