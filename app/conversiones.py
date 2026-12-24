"""Paso entre pesos/kilos (lo que ve la gente) y los enteros que se guardan."""
from decimal import Decimal


def a_centavos(pesos):
    return int(Decimal(str(pesos)) * 100)


def a_milesimas(cantidad):
    return int(Decimal(str(cantidad)) * 1000)


def pesos(centavos):
    return f"{Decimal(centavos) / 100:.2f}"


def cantidad(milesimas):
    valor = Decimal(milesimas) / 1000
    return f"{valor:.3f}" if milesimas % 1000 else str(milesimas // 1000)


def importe(precio_centavos, milesimas):
    """Precio por unidad por cantidad, redondeando el medio centavo hacia arriba."""
    return (precio_centavos * milesimas + 500) // 1000
