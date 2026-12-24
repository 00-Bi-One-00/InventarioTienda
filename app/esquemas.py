"""Datos que recibe la API, con sus validaciones."""
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Entrada(BaseModel):
    # Un campo mal escrito es un error; no se ignora en silencio.
    model_config = ConfigDict(extra="forbid")


class PinEntrada(Entrada):
    usuario_id: int
    pin: str = Field(pattern=r"^\d{4}$")


class AperturaCaja(Entrada):
    fondo_inicial: Decimal = Field(ge=0, le=1_000_000, decimal_places=2)


class LineaVenta(Entrada):
    producto_id: int
    cantidad: Decimal = Field(gt=0, le=10_000, decimal_places=3)
    # Precio solo para esta venta; no cambia el precio general.
    precio_especial: Decimal | None = Field(default=None, ge=0, le=100_000, decimal_places=2)


class VentaNueva(Entrada):
    lineas: list[LineaVenta] = Field(min_length=1, max_length=200)
    metodo: Literal["efectivo", "tarjeta", "fiado"]
    cliente_id: int | None = None
    recibido: Decimal | None = Field(default=None, ge=0, le=1_000_000, decimal_places=2)


class TicketEnEspera(Entrada):
    lineas: list[LineaVenta] = Field(min_length=1, max_length=200)


class ClienteNuevo(Entrada):
    nombre: str = Field(min_length=1, max_length=60)
    limite: Decimal = Field(ge=0, le=100_000, decimal_places=2)


class Abono(Entrada):
    monto: Decimal = Field(gt=0, le=1_000_000, decimal_places=2)
    metodo: Literal["efectivo", "tarjeta"]


class MovimientoEfectivo(Entrada):
    tipo: Literal["entrada", "salida"]
    monto: Decimal = Field(gt=0, le=1_000_000, decimal_places=2)
    motivo: str = Field(max_length=40)
    nota: str = Field(default="", max_length=120)
    # Solo para "Retiro del dueño" cuando lo registra alguien más.
    pin_dueno: str | None = Field(default=None, pattern=r"^\d{4}$")


class CierreCaja(Entrada):
    turno_id: int
    contado: Decimal = Field(ge=0, le=10_000_000, decimal_places=2)
    nota: str = Field(default="", max_length=200)
