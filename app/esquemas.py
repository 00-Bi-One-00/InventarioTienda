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
    metodo: Literal["efectivo", "tarjeta"]
    recibido: Decimal | None = Field(default=None, ge=0, le=1_000_000, decimal_places=2)
