# Control de la tienda: punto de venta para abarrotes

Punto de venta e inventario en español, pensado para que casi cualquier tienda
pequeña pueda instalarlo y usarlo. Funciona en la computadora de la tienda, sin
mensualidades y sin depender de internet para vender.

Es un proyecto de portafolio. Trabaja en varios equipos: una computadora principal
con el servidor y la base de datos, y otras cajas conectadas por la red local.

![Pantalla de ventas](docs/img/ventas.png)

## Qué hace

- Ventas con lector de códigos, venta por kilo, ventas en espera y mayoreo.
- Inventario, entradas de mercancía, precios y alta de productos desde Excel.
- Fiado, apertura y corte de caja, devoluciones y cancelaciones.
- Usuarios con PIN y permisos de dueño o vendedor.
- Resumen de la semana y lista de compras, con envío por Telegram.
- Notas y pendientes, y respaldo diario en la computadora, USB o Google Drive.

![Inventario](docs/img/inventario.png)
![Resumen de la semana](docs/img/dashboard.png)

## Instalar en Windows 10 u 11 (64 bits)

1. Descarga `Instalar-ControlTienda.exe` de la página de versiones (Releases).
2. Ábrelo. Si Windows muestra "Windows protegió su PC", usa "Más información" y
   "Ejecutar de todas formas": el instalador no está firmado.
3. Elige "Computadora principal" o "Caja adicional".
4. En la principal, la primera vez, escribe el nombre de la tienda y crea la
   cuenta del dueño. Anota el código de recuperación.
5. Carga tus productos en Inventario, "Importar desde Excel".

En la principal, el servidor corre sin ventana: cerrar la ventana de ventas no lo
apaga. Los datos quedan en `%LOCALAPPDATA%\TiendaInventario`; actualizar o
desinstalar no los borra.

## Cómo está hecho

- Servidor: Python 3.13 con FastAPI, base de datos SQLite.
- Pantallas: HTML, CSS y JavaScript sin frameworks.
- Ventana: [Tauri](https://tauri.app) (Rust), que muestra las pantallas con WebView2.
- Instalador: PyInstaller e Inno Setup, armado en GitHub Actions, que además corre
  las pruebas en Windows. Para publicar una versión se sube una etiqueta `v1.1.0`.

## Red y seguridad

```mermaid
flowchart LR
    subgraph LAN["Red local de la tienda"]
        P["Computadora principal<br/>servidor TCP 8765 + SQLite<br/>ventana de ventas"]
        C["Caja adicional<br/>ventana o navegador"]
    end
    C -- "HTTP, equipo vinculado + PIN" --> P
    P -- "HTTPS 443, opcional" --> T["api.telegram.org"]
```

### Conectar otra caja

1. En la principal: Ajustes, "Equipos", activa el acceso por red.
2. Si Windows pregunta por el firewall, permite el acceso solo en redes privadas.
3. En la otra computadora instala como "Caja adicional" y escribe la dirección que
   muestra Ajustes. También sirve abrir esa dirección en un navegador.
4. Genera un código en la principal y escríbelo en la caja adicional.

### Controles

- La red viene apagada: el servidor solo escucha en `127.0.0.1`.
- Cada caja se vincula con un código de un solo uso que vence en 10 minutos.
- Respaldos, equipos y red solo se administran desde la computadora principal.
- El bloqueo por PIN incorrecto dura cada vez el doble.
- Se revisan las cabeceras `Host` y `Origin` (contra DNS rebinding y peticiones de
  otras páginas), se envía una política de contenido (CSP) y se limita el tamaño
  de cada petición.
- La conexión **no va cifrada**: úsalo en una red de confianza, separada de la de
  clientes, y no abras el puerto a internet.

El detalle de riesgos y límites está en [SEGURIDAD.md](SEGURIDAD.md).

### Cómo comprobarlo

Con datos de prueba y solo en una red propia. `IP` es la dirección de la principal.

| Prueba | Qué se espera |
| --- | --- |
| `nmap -p 8765 IP` con la red apagada | El puerto no aparece abierto |
| `curl -i http://IP:8765/api/usuarios` desde un equipo sin vincular, con la red activada | `403` |
| `curl -i -H "Host: otro.example" http://127.0.0.1:8765/api/usuarios` en la principal | `400` |
| Capturar con Wireshark (`tcp.port == 8765`) al entrar desde otra caja | El PIN se ve en claro: es el límite de no usar HTTPS |

## Laboratorio de pruebas

El sistema se probó con virtualización, sin equipos físicos dedicados:

- Anfitrión Debian con KVM/libvirt.
- Máquinas virtuales con Windows 10 y Windows 11, comunicadas por la red virtual.
- Instalación desde el instalador, roles de computadora principal y caja
  adicional, vinculación y ventas desde ambas.
- GitHub Actions compila, ejecuta las pruebas e instala el programa en un Windows
  limpio antes de entregar el instalador.

## Dejar encendida la computadora principal

Windows puede quedarse encendido todo el día; lo que detiene al servidor es la
suspensión o que se apague el equipo. Con el acceso por red activado, el
programa pide a Windows que no se suspenda solo (la pantalla sí puede apagarse).
Además conviene:

- En Configuración, Sistema, Energía: poner "Suspender" en **Nunca** con el equipo conectado.
- No cerrar la tapa (si es laptop) ni usar "Suspender" al final del día.
- En Windows Update, definir las **horas activas** con el horario de la tienda.
- Dejar marcado en el instalador "Encender el servidor al iniciar Windows". Tras
  un reinicio, alguien tiene que iniciar sesión.
- Usar un regulador o, mejor, un no-break.

## Créditos

- Desarrollo (código, pruebas automáticas y revisión de seguridad): **Claude**,
  asistente de IA de Anthropic.
- Idea, requisitos, decisiones, laboratorio virtual y pruebas de uso:
  [@00-Bi-One-00](https://github.com/00-Bi-One-00).

# Para desarrollar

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

## Contenido

- `desktop/`: la ventana hecha con Tauri. `src-tauri/src/main.rs` es el código en
  Rust y `ui/index.html` la página de conexión.
- `tienda.py`: arranque del servidor instalado.
- `app/schema.sql`: tablas y reglas.
- `app/db.py`: conexión.
- `app/main.py`: rutas de la API.
- `app/static/`: pantallas (HTML, CSS, JavaScript y la fuente Inter).
- `app/ventas.py`: reglas de venta.
- `app/resumen.py`: resumen semanal y lista de compras.
- `app/telegram.py`: envío de la lista por Telegram.
- `app/equipos.py`: acceso desde otras cajas de la red local.
- `app/importar.py`: alta de productos desde Excel.
- `app/tienda_datos.py`: nombre de la tienda y código de recuperación.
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
