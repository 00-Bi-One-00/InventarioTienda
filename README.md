# Inventario y ventas para tienda de abarrotes

Aplicación web local (FastAPI + SQLite). Ya tiene la base de datos, el catálogo de
prueba y la API de acceso con PIN, apertura de caja y ventas (efectivo y tarjeta).
Todavía no tiene las pantallas.

## Preparar en Debian (Python 3.13)

    sudo apt install python3-venv
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements-dev.txt
    python3 -m unittest -v        # pruebas
    python3 -m app.cargar_datos   # crea datos/tienda.db (solo la primera vez)

## Usar la API

    source .venv/bin/activate
    uvicorn app.main:app --reload

Abre http://127.0.0.1:8000/docs. Orden para probar:

1. `POST /api/sesion` con `{"usuario_id": 2, "pin": "2222"}` y copia el token.
2. Botón **Authorize**, pega el token.
3. `POST /api/caja/abrir` con `{"fondo_inicial": "500"}`.
4. `GET /api/productos` con `q=101` y anota el `id`.
5. `POST /api/ventas`:
   `{"lineas": [{"producto_id": 1, "cantidad": "1.250"}], "metodo": "efectivo", "recibido": "50"}`

Sin token, la venta queda como "Venta rápida" (no permite precio especial).
Para detener el programa: Ctrl+C.

## Contenido

- `app/schema.sql`: tablas y reglas.
- `app/db.py`: conexión.
- `app/main.py`: rutas de la API.
- `app/ventas.py`: reglas de venta.
- `app/seguridad.py`: PIN y sesiones.
- `app/cargar_datos.py`: carga el catálogo y los usuarios de prueba.
- `datos/catalogo_prueba.csv`: productos con precios inventados; se puede abrir en LibreOffice.

## Reglas importantes

- El dinero se guarda en centavos y las cantidades en milésimas (1.250 kg = 1250).
- La existencia cambia solo al registrar un movimiento; los movimientos no se borran.
- La base de datos (`*.db`) no se sube a Git.
- Los PIN de prueba se cambian antes de instalar en la tienda.
