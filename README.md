# Inventario y ventas para tienda de abarrotes

Aplicación web local (FastAPI + SQLite). Esta primera etapa contiene la base de
datos y el catálogo de prueba; todavía no tiene pantallas ni API.

## Probar en Debian (Python 3.13)

    python3 -m unittest -v        # pruebas
    python3 -m app.cargar_datos   # crea datos/tienda.db

Esta etapa no requiere instalar dependencias.

## Entorno virtual (para la API, siguiente etapa)

    sudo apt install python3-venv
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt

## Contenido

- `app/schema.sql`: tablas y reglas.
- `app/db.py`: conexión.
- `app/cargar_datos.py`: carga el catálogo y los usuarios de prueba.
- `datos/catalogo_prueba.csv`: productos con precios inventados; se puede abrir en LibreOffice.

## Reglas importantes

- El dinero se guarda en centavos y las cantidades en milésimas (1.250 kg = 1250).
- La existencia cambia solo al registrar un movimiento; los movimientos no se borran.
- La base de datos (`*.db`) no se sube a Git.
- Los PIN de prueba se cambian antes de instalar en la tienda.
