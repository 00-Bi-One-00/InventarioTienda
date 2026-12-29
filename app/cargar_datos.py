"""Crea la base de datos de prueba.  Uso:  python3 -m app.cargar_datos

Los precios, costos y existencias son inventados. Los códigos de barras quedan
vacíos: se registran escaneando el producto real con la pistola.
"""
import csv
import sys

from . import db
from .conversiones import a_centavos as centavos
from .conversiones import a_milesimas as milesimas

CATALOGO = db.RAIZ / "datos" / "catalogo_prueba.csv"

# PIN de prueba. Se cambian antes de instalar en la tienda.
USUARIOS = [
    ("Don Pedro", "dueno", "1111"),
    ("Rosa", "vendedor", "2222"),
    ("Luis", "vendedor", "3333"),
    ("Carmen", "vendedor", "4444"),
    ("Ana", "vendedor", "5555"),
]


def cargar(con):
    for nombre, rol, pin in USUARIOS:
        hash_, sal = db.cifrar_pin(pin)
        con.execute("INSERT INTO usuarios (nombre, rol, pin_hash, pin_sal) VALUES (?,?,?,?)",
                    (nombre, rol, hash_, sal))
    cargar_catalogo(con)


def cargar_catalogo(con):
    """Los productos de ejemplo, sin usuarios."""
    with open(CATALOGO, encoding="utf-8", newline="") as archivo:
        for fila in csv.DictReader(archivo):
            con.execute("INSERT OR IGNORE INTO categorias (nombre) VALUES (?)", (fila["categoria"],))
            categoria = con.execute("SELECT id FROM categorias WHERE nombre = ?",
                                    (fila["categoria"],)).fetchone()[0]
            producto = con.execute(
                """INSERT INTO productos (nombre, categoria_id, codigo_corto, unidad,
                       precio, costo, minimo, precio_cambiante)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (fila["nombre"], categoria, fila["codigo_corto"] or None, fila["unidad"],
                 centavos(fila["precio"]), centavos(fila["costo"]), milesimas(fila["minimo"]),
                 int(fila["precio_cambiante"]))).lastrowid
            if milesimas(fila["existencia"]):
                con.execute("""INSERT INTO movimientos_inventario (producto_id, tipo, cantidad)
                               VALUES (?, 'inicial', ?)""", (producto, milesimas(fila["existencia"])))

    def id_de(nombre):
        return con.execute("SELECT id FROM productos WHERE nombre = ?", (nombre,)).fetchone()[0]

    jabon = id_de("Jabón de barra 400 g")
    for nombre, piezas, costo in [("Pieza", 1, 21), ("Caja grande", 40, 840), ("Caja chica", 20, 430)]:
        con.execute("INSERT INTO presentaciones (producto_id, nombre, cantidad, costo) VALUES (?,?,?,?)",
                    (jabon, nombre, milesimas(piezas), centavos(costo)))
    for producto, niveles in [(jabon, [(10, 26), (20, 25)]),
                              (id_de("Coca-Cola 600 ml"), [(12, 18), (24, 17)])]:
        for desde, precio in niveles:
            con.execute("INSERT INTO precios_mayoreo VALUES (?,?,?)",
                        (producto, milesimas(desde), centavos(precio)))


def main():
    if db.RUTA_BD.exists():
        sys.exit(f"Ya existe {db.RUTA_BD}. No se sobrescribe; bórrala tú si quieres empezar de cero.")
    con = db.conectar()
    db.crear_esquema(con)
    with con:
        cargar(con)
    total = con.execute("SELECT COUNT(*) FROM productos").fetchone()[0]
    print(f"Base de datos creada en {db.RUTA_BD} con {total} productos.")
    for fila in con.execute("SELECT estado, COUNT(*) AS n FROM v_inventario GROUP BY estado"):
        print(f"  {fila['estado']}: {fila['n']}")
    con.close()


if __name__ == "__main__":
    main()
