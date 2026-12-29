"""Alta de muchos productos a la vez desde un archivo de Excel.

Se agregan solo productos nuevos; los que ya existen no se tocan. Si algún
renglón tiene un error, no se guarda ninguno.
"""
import io
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .conversiones import a_centavos, a_milesimas
from .inventario import escritura

# (título de la columna, ancho)
COLUMNAS = [("Nombre", 36), ("Categoría", 18), ("Unidad", 10), ("Precio", 10), ("Costo", 10),
            ("Mínimo", 10), ("Existencia", 12), ("Código de barras", 20), ("Código corto", 14)]
UNIDADES = {"pieza": "pieza", "piezas": "pieza", "pza": "pieza", "kg": "kg", "kilo": "kg", "kilos": "kg"}
MAX_BYTES = 5_000_000
MAX_RENGLONES = 5000


def plantilla():
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Productos"
    for i, (titulo, ancho) in enumerate(COLUMNAS, start=1):
        celda = hoja.cell(1, i, titulo)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor="17663F")
        hoja.column_dimensions[celda.column_letter].width = ancho
    # Los códigos son texto, para que Excel no les quite ceros ni los redondee.
    for fila in range(2, 1001):
        hoja.cell(fila, 8).number_format = "@"
        hoja.cell(fila, 9).number_format = "@"
    hoja.freeze_panes = "A2"

    ayuda = libro.create_sheet("Instrucciones")
    ayuda.column_dimensions["A"].width = 100
    for renglon in (
            "Escribe un producto por renglón en la hoja Productos y guarda como .xlsx.",
            "Obligatorios: Nombre, Categoría, Unidad (pieza o kg) y Precio.",
            "Si los dejas vacíos, Costo, Mínimo y Existencia valen 0.",
            "Código de barras: puedes escanearlo con la pistola sobre la celda.",
            "Código corto: hasta 4 números, para lo que no tiene código de barras.",
            "Ejemplo: Galletas de avena 200 g | Galletas | pieza | 22.50 | 17 | 6 | 12",
    ):
        ayuda.append([renglon])
        ayuda.cell(ayuda.max_row, 1).alignment = Alignment(wrap_text=True)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def _texto(valor):
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return "" if valor is None else " ".join(str(valor).split())


def _numero(valor, nombre, decimales, maximo, obligatorio=False):
    texto = _texto(valor).replace("$", "").replace(" ", "")
    if isinstance(valor, str):
        texto = texto.replace(",", "")
    if not texto:
        if obligatorio:
            raise ValueError(f"falta {nombre}")
        return Decimal(0)
    try:
        numero = Decimal(texto)
        # Excel guarda 0.1 + 0.2 como 0.30000000000000004.
        redondo = round(numero, decimales)
    except InvalidOperation:
        raise ValueError(f"{nombre} no es un número") from None
    if not numero.is_finite() or abs(numero - redondo) > Decimal("0.000001"):
        raise ValueError(f"{nombre} tiene demasiados decimales")
    if not 0 <= redondo <= maximo:
        raise ValueError(f"{nombre} está fuera de lo permitido")
    return redondo


def _producto(celdas):
    nombre, categoria, unidad, precio, costo, minimo, existencia, barras, corto = celdas
    nombre, categoria = _texto(nombre), _texto(categoria)
    barras, corto = _texto(barras), _texto(corto)
    if not nombre or len(nombre) > 80:
        raise ValueError("falta el nombre o es de más de 80 letras")
    if not categoria or len(categoria) > 40:
        raise ValueError("falta la categoría o es de más de 40 letras")
    unidad = UNIDADES.get(_texto(unidad).lower())
    if unidad is None:
        raise ValueError("la unidad debe ser pieza o kg")
    if len(barras) > 32:
        raise ValueError("el código de barras es demasiado largo")
    if corto and not (corto.isascii() and corto.isdigit() and len(corto) <= 4):
        raise ValueError("el código corto son hasta 4 números")
    producto = {
        "nombre": nombre, "categoria": categoria, "unidad": unidad,
        "precio": a_centavos(_numero(precio, "el precio", 2, 100_000, obligatorio=True)),
        "costo": a_centavos(_numero(costo, "el costo", 2, 100_000)),
        "minimo": a_milesimas(_numero(minimo, "el mínimo", 3, 10_000)),
        "existencia": a_milesimas(_numero(existencia, "la existencia", 3, 100_000)),
        "codigo_barras": barras or None, "codigo_corto": corto or None,
    }
    if unidad == "pieza" and (producto["minimo"] % 1000 or producto["existencia"] % 1000):
        raise ValueError("por pieza, el mínimo y la existencia son números enteros")
    return producto


def _renglones(archivo):
    if len(archivo) > MAX_BYTES:
        raise HTTPException(413, "El archivo es demasiado grande")
    try:
        libro = load_workbook(io.BytesIO(archivo), read_only=True, data_only=True)
        hoja = libro["Productos"] if "Productos" in libro.sheetnames else libro.worksheets[0]
        filas = []
        for numero, fila in enumerate(hoja.iter_rows(values_only=True), start=1):
            if numero > MAX_RENGLONES + 1:
                raise HTTPException(413, f"Máximo {MAX_RENGLONES} productos por archivo")
            filas.append((numero, (list(fila) + [None] * len(COLUMNAS))[:len(COLUMNAS)]))
    except HTTPException:
        raise
    except Exception:  # openpyxl falla de muchas formas con archivos que no son .xlsx
        raise HTTPException(422, "No se pudo leer. Guarda el archivo como Excel (.xlsx).") from None
    if not filas or [_texto(c) for c in filas[0][1]] != [t for t, _ in COLUMNAS]:
        raise HTTPException(422, "Las columnas no son las de la plantilla. Descárgala y úsala.")
    return [(n, celdas) for n, celdas in filas[1:] if any(_texto(c) for c in celdas)]


def _clasificar(con, archivo):
    """Devuelve (nuevos, ya existentes, errores)."""
    nuevos, existentes, errores = [], [], []
    vistos = {}
    for numero, celdas in _renglones(archivo):
        try:
            producto = _producto(celdas)
        except ValueError as error:
            errores.append({"fila": numero, "mensaje": str(error)})
            continue
        claves = [(campo, producto[campo].casefold())
                  for campo in ("nombre", "codigo_barras", "codigo_corto") if producto[campo]]
        repetido = next((vistos[c] for c in claves if c in vistos), None)
        if repetido:
            errores.append({"fila": numero, "mensaje": f"repite nombre o código del renglón {repetido}"})
            continue
        vistos.update(dict.fromkeys(claves, numero))
        iguales = {f["nombre"] for f in con.execute(
            "SELECT nombre FROM productos WHERE nombre = ? OR codigo_barras = ? OR codigo_corto = ?",
            (producto["nombre"], producto["codigo_barras"], producto["codigo_corto"]))}
        if iguales:
            existentes.append(producto["nombre"])
        else:
            nuevos.append(producto)
    if not (nuevos or existentes or errores):
        raise HTTPException(422, "El archivo no tiene productos")
    return nuevos, existentes, errores


def revisar(con, archivo):
    """Qué pasaría al importar, sin guardar nada."""
    nuevos, existentes, errores = _clasificar(con, archivo)
    return {"nuevos": [p["nombre"] for p in nuevos], "existentes": existentes, "errores": errores}


def importar(con, archivo, usuario):
    with escritura(con):
        nuevos, existentes, errores = _clasificar(con, archivo)
        if errores:
            raise HTTPException(422, "Corrige los errores del archivo antes de importar")
        for p in nuevos:
            con.execute("INSERT OR IGNORE INTO categorias (nombre) VALUES (?)", (p["categoria"],))
            categoria = con.execute("SELECT id FROM categorias WHERE nombre = ?",
                                    (p["categoria"],)).fetchone()[0]
            producto = con.execute(
                """INSERT INTO productos (nombre, categoria_id, codigo_barras, codigo_corto,
                       unidad, precio, costo, minimo) VALUES (?,?,?,?,?,?,?,?)""",
                (p["nombre"], categoria, p["codigo_barras"], p["codigo_corto"], p["unidad"],
                 p["precio"], p["costo"], p["minimo"])).lastrowid
            if p["existencia"]:
                con.execute("""INSERT INTO movimientos_inventario
                                   (producto_id, tipo, cantidad, usuario_id)
                               VALUES (?, 'inicial', ?, ?)""", (producto, p["existencia"], usuario["id"]))
    return {"importados": len(nuevos), "omitidos": len(existentes)}
