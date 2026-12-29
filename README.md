# Inventario y ventas para tienda de abarrotes

Aplicación web local (FastAPI + SQLite). Ya tiene la base de datos, el catálogo de
prueba, la API y la pantalla de acceso, apertura de caja, ventas (efectivo, tarjeta y fiado), ventas en espera, cuentas de fiado, entradas y salidas de efectivo, corte de caja,
entradas de mercancía, inventario, edición de precios, registro de productos, devoluciones y cancelaciones,
y el resumen de la semana con la lista de compras (solo el dueño), que también se
envía por Telegram.

## Preparar en Debian (Python 3.13)

    sudo apt install python3-venv
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements-dev.txt
    python3 -m unittest -v        # pruebas
    python3 -m app.cargar_datos   # crea datos/tienda.db (solo la primera vez)

## Usar el sistema

    source .venv/bin/activate
    uvicorn app.main:app --reload

Abre http://127.0.0.1:8000 en el navegador. Para detener el programa: Ctrl+C.

## Usar la API

Con el programa en marcha, abre http://127.0.0.1:8000/docs. Orden para probar:

1. `POST /api/sesion` con `{"usuario_id": 2, "pin": "2222"}` y copia el token.
2. Botón **Authorize**, pega el token.
3. `POST /api/caja/abrir` con `{"fondo_inicial": "500"}`.
4. `GET /api/productos` con `q=101` y anota el `id`.
5. `POST /api/ventas`:
   `{"lineas": [{"producto_id": 1, "cantidad": "1.250"}], "metodo": "efectivo", "recibido": "50"}`

Sin token, la venta queda como "Venta rápida" (no permite precio especial).

## Instalador para Windows

GitHub arma el instalador (pestaña Actions, flujo "Instalador de Windows"); el
archivo `Instalar-ControlTienda.exe` queda en los artefactos de la ejecución.
El programa instalado guarda la base de datos en
`%LOCALAPPDATA%\TiendaInventario`; desinstalar o actualizar no la borra.

## Contenido

- `app/schema.sql`: tablas y reglas.
- `app/db.py`: conexión.
- `app/main.py`: rutas de la API.
- `app/static/`: pantallas (HTML, CSS, JavaScript y la fuente Inter).
- `app/ventas.py`: reglas de venta.
- `app/resumen.py`: resumen semanal y lista de compras.
- `app/telegram.py`: envío de la lista por Telegram.
- `app/usuarios.py`: cuenta del dueño al primer arranque y administración de usuarios.
- `app/notas.py`: notas y pendientes que se agregan a la lista de compras.
- `app/respaldo.py`: respaldo diario y recuperación (copias en `datos/respaldos`,
  USB o Google Drive; la clave de Telegram no se copia).
- `app/seguridad.py`: PIN y sesiones.
- `app/cargar_datos.py`: carga el catálogo y los usuarios de prueba.
- `datos/catalogo_prueba.csv`: productos con precios inventados; se puede abrir en LibreOffice.

## Reglas importantes

- El dinero se guarda en centavos y las cantidades en milésimas (1.250 kg = 1250).
- La existencia cambia solo al registrar un movimiento; los movimientos no se borran.
- La base de datos (`*.db`) no se sube a Git.
- La clave del bot de Telegram se guarda en la base de datos; se escribe en
  la pantalla Ajustes y nunca se sube a Git.
- El programa instalado no trae usuarios: al abrirlo pide crear la cuenta del
  dueño. Los PIN de prueba solo existen en la base de desarrollo.
