"""Evita que Windows suspenda la computadora principal mientras atiende a otras cajas."""
import sys

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def mantener_despierta(activar):
    """Vale mientras viva el hilo que lo pide. La pantalla sí se puede apagar."""
    if sys.platform != "win32":
        return
    import ctypes
    ctypes.windll.kernel32.SetThreadExecutionState(
        ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if activar else 0))
