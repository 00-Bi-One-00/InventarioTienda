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


class Presentacion(Entrada):
    nombre: str = Field(min_length=1, max_length=40)
    cantidad: Decimal = Field(gt=0, le=10_000, decimal_places=3)
    costo: Decimal = Field(ge=0, le=1_000_000, decimal_places=2)


class NivelMayoreo(Entrada):
    desde: Decimal = Field(gt=0, le=10_000, decimal_places=3)
    precio: Decimal = Field(ge=0, le=100_000, decimal_places=2)


class ProductoDatos(Entrada):
    nombre: str = Field(min_length=1, max_length=80)
    categoria: str = Field(min_length=1, max_length=40)
    unidad: Literal["pieza", "kg"]
    codigo_barras: str = Field(default="", max_length=32)
    codigo_corto: str = Field(default="", pattern=r"^\s*\d{0,4}\s*$")
    precio: Decimal = Field(ge=0, le=100_000, decimal_places=2)
    costo: Decimal = Field(default=Decimal(0), ge=0, le=100_000, decimal_places=2)
    minimo: Decimal = Field(default=Decimal(0), ge=0, le=10_000, decimal_places=3)
    precio_cambiante: bool = False
    presentaciones: list[Presentacion] = Field(default=[], max_length=10)
    mayoreo: list[NivelMayoreo] = Field(default=[], max_length=5)


class LineaEntrada(Entrada):
    producto_id: int
    cantidad: Decimal = Field(gt=0, le=100_000, decimal_places=3)
    costo: Decimal = Field(ge=0, le=100_000, decimal_places=2)
    # Precio de venta nuevo, si cambió.
    precio: Decimal | None = Field(default=None, ge=0, le=100_000, decimal_places=2)


class EntradaMercancia(Entrada):
    proveedor: str = Field(default="", max_length=80)
    lineas: list[LineaEntrada] = Field(min_length=1, max_length=300)


class Ajuste(Entrada):
    producto_id: int
    tipo: Literal["merma", "ajuste"]
    cantidad: Decimal = Field(ge=0, le=100_000, decimal_places=3)


class CambioPrecio(Entrada):
    producto_id: int
    precio: Decimal = Field(ge=0, le=100_000, decimal_places=2)


class CambiosPrecio(Entrada):
    cambios: list[CambioPrecio] = Field(min_length=1, max_length=300)


class LineaDevuelta(Entrada):
    venta_linea_id: int
    cantidad: Decimal = Field(gt=0, le=100_000, decimal_places=3)
    destino: Literal["anaquel", "merma"]


class Devolucion(Entrada):
    venta_id: int
    motivo: str = Field(min_length=1, max_length=80)
    lineas: list[LineaDevuelta] = Field(min_length=1, max_length=200)


class Cancelacion(Entrada):
    # No hace falta si quien atiende es el dueño.
    pin_dueno: str | None = Field(default=None, pattern=r"^\d{4}$")


class TelegramClave(Entrada):
    clave: str = Field(max_length=200)


class TelegramChat(Entrada):
    chat_id: int


class RespaldoAjustes(Entrada):
    hora: int = Field(ge=0, le=23)
    dias: int = Field(ge=1, le=365)
    usb: str = Field(default="", max_length=300)
    nube: str = Field(default="", max_length=300)


class Restauracion(Entrada):
    nombre: str = Field(max_length=60)
    pin_dueno: str = Field(pattern=r"^\d{4}$")


class NotaNueva(Entrada):
    texto: str = Field(min_length=1, max_length=200)


class NotaEstado(Entrada):
    hecha: bool


class PrimerUsuario(Entrada):
    nombre: str = Field(min_length=1, max_length=30)
    pin: str = Field(pattern=r"^\d{4}$")
    ejemplos: bool = False
    tienda: str = Field(default="", max_length=40)


class UsuarioDatos(Entrada):
    nombre: str = Field(min_length=1, max_length=30)
    rol: Literal["dueno", "vendedor"]
    # Vacío al editar: se conserva el PIN que ya tiene.
    pin: str | None = Field(default=None, pattern=r"^\d{4}$")
    activo: bool = True


class NombreTienda(Entrada):
    nombre: str = Field(max_length=40)


class CodigoNuevo(Entrada):
    pin_dueno: str = Field(pattern=r"^\d{4}$")


class RecuperarPin(Entrada):
    codigo: str = Field(min_length=1, max_length=40)
    usuario_id: int
    pin: str = Field(pattern=r"^\d{4}$")


class Vincular(Entrada):
    codigo: str = Field(pattern=r"^\d{6}$")
    nombre: str = Field(default="", max_length=30)


class Red(Entrada):
    activa: bool
