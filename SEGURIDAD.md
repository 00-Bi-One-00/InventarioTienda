# Seguridad

Este programa está pensado para una tienda pequeña y una red local de confianza.
**No se debe abrir a internet** (no redirijas puertos en el módem).

## Qué protege

| Riesgo | Defensa |
| --- | --- |
| Alguien en la red intenta usar el programa | La red viene apagada; cada caja se vincula con un código de 6 dígitos, de un solo uso, que vence en 10 minutos |
| Adivinar un PIN | Bloqueo tras 5 fallos, que dura el doble cada vez (hasta una hora) |
| Cambios delicados desde otra caja | Respaldos, equipos, red y recuperación solo en la computadora principal |
| Una página de internet que intenta manejar la tienda desde el navegador | Se revisan la dirección y el origen de cada pedido, y las pantallas solo cargan archivos propios |
| Pedidos enormes para tumbar el servidor | Límite de 6 MB |
| Robo de la memoria USB con el respaldo | La clave del bot de Telegram no se copia; los PIN se guardan cifrados (PBKDF2) |
| Inyección SQL o código en las pantallas | Consultas con parámetros; las pantallas escriben texto, nunca HTML |

## Límites conocidos

- **La comunicación entre cajas no va cifrada (HTTP).** Quien tenga acceso a la
  misma red podría ver los PIN. Usa cable o un Wi-Fi propio con contraseña,
  separado del que se presta a clientes.
- **Un PIN de 4 dígitos es corto** y quien tenga una copia de la base de datos
  puede probarlos todos. Cuida la computadora y la memoria USB.
- **La base de datos y los respaldos no van cifrados.** Incluyen clientes y sus deudas.
- La venta rápida y las ventas en espera no piden PIN, a propósito.
- El instalador no está firmado, así que Windows muestra una advertencia.

## Revisión más reciente (diciembre de 2026)

`pip-audit` y `cargo audit` sin vulnerabilidades conocidas, y sin claves ni
contraseñas reales en el historial del repositorio. Fue una revisión propia del
código, no una auditoría de un tercero.
