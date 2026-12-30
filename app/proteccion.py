"""Defensas del servidor contra páginas ajenas y pedidos abusivos."""
import ipaddress
import socket
from urllib.parse import urlsplit

MAX_CUERPO = 6_000_000  # un poco más que el Excel más grande que se acepta

# Las pantallas solo cargan lo suyo y no se pueden meter dentro de otra página.
CABECERAS = {
    "Content-Security-Policy":
        "default-src 'self'; object-src 'none'; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


def _anfitrion_valido(cabecera):
    """Solo una dirección IP o el nombre de esta computadora.

    Evita que una página de internet apunte su propio dominio a la tienda
    (DNS rebinding) y la maneje desde el navegador de alguien."""
    try:
        nombre = urlsplit(f"//{cabecera}").hostname or ""
    except ValueError:
        return False
    try:
        ipaddress.ip_address(nombre)
        return True
    except ValueError:
        propio = socket.gethostname().lower()
        return nombre in ("localhost", propio, f"{propio}.local")


def motivo_de_rechazo(metodo, cabeceras):
    """None si el pedido se puede atender; si no, (código, mensaje)."""
    anfitrion = cabeceras.get("host", "")
    if not _anfitrion_valido(anfitrion):
        return 400, "Dirección no permitida"
    if metodo in ("GET", "HEAD", "OPTIONS"):
        return None
    origen = cabeceras.get("origin")
    if origen is not None and urlsplit(origen).netloc.lower() != anfitrion.lower():
        return 403, "El pedido viene de otra página"
    largo = cabeceras.get("content-length")
    if "transfer-encoding" in cabeceras or (largo and int(largo) > MAX_CUERPO):
        return 413, "El pedido es demasiado grande"
    return None
