"""API del sistema.  Arrancar con:  uvicorn app.main:app --reload"""
import asyncio
import logging
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles

from . import caja as cortes
from . import db, devoluciones, equipos, espera, fiado, importar, inventario, notas, proteccion, respaldo, resumen, telegram, tienda_datos, usuarios as cuentas, ventas
from .conversiones import a_centavos, cantidad, pesos
from .esquemas import (Abono, Ajuste, AperturaCaja, CambiosPrecio, Cancelacion, CierreCaja,
                       ClienteNuevo, Devolucion,
                       EntradaMercancia, MovimientoEfectivo, PinEntrada, ProductoDatos,
                       RespaldoAjustes, Restauracion,
                       NotaNueva, NotaEstado,
                       PrimerUsuario, UsuarioDatos,
                       CodigoNuevo, NombreTienda, RecuperarPin,
                       Red, Vincular,
                       TicketEnEspera, TelegramChat, TelegramClave, VentaNueva)
from .seguridad import Sesiones

EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
LOCALES = ("127.0.0.1", "::1")
# Lo delicado solo se hace sentado en la computadora principal.
SOLO_PRINCIPAL = ("/api/respaldo", "/api/equipos", "/api/red", "/api/recuperar", "/api/tienda/codigo")
PANTALLAS = Path(__file__).resolve().parent / "static"
bearer = HTTPBearer(auto_error=False, description="Token que entrega POST /api/sesion")


def crear_app(ruta_bd=db.RUTA_BD):
    async def tareas_programadas():
        # Cada minuto se revisa si toca el respaldo o la lista del viernes.
        while True:
            for revisar in (respaldo.revisar, telegram.revisar):
                try:
                    await asyncio.to_thread(revisar, Path(ruta_bd))
                except Exception:
                    logging.getLogger("uvicorn.error").exception("Falló una tarea programada")
            await asyncio.sleep(60)

    @asynccontextmanager
    async def ciclo(_app):
        tarea = asyncio.create_task(tareas_programadas())
        yield
        tarea.cancel()

    app = FastAPI(title="Inventario y ventas", lifespan=ciclo)
    sesiones = Sesiones()
    recuperacion = tienda_datos.Recuperacion()
    vinculacion = equipos.Vinculacion()

    if Path(ruta_bd).exists():
        con = db.conectar(ruta_bd)
        db.actualizar_esquema(con)
        con.close()

    def es_local(request):
        return request.client is not None and request.client.host in LOCALES

    def permiso_remoto(request):
        """Para quien no es la computadora principal: None si puede pasar, o el motivo."""
        ruta = request.url.path
        con = db.conectar(ruta_bd)
        try:
            if not equipos.red_activa(con):
                return "El acceso desde otras computadoras está apagado"
            # Las pantallas y lo necesario para vincularse no piden clave.
            if ruta in ("/api/equipo", "/api/vincular"):
                return None
            if ruta.startswith(("/docs", "/redoc", "/openapi")):
                return "Solo en la computadora principal"
            if not ruta.startswith("/api"):
                return None
            if ruta.startswith(SOLO_PRINCIPAL) or (ruta == "/api/configurar" and request.method != "GET"):
                return "Esto solo se hace en la computadora principal"
            if not equipos.reconoce(con, request.cookies.get("equipo")):
                return "Esta caja no está vinculada"
            return None
        finally:
            con.close()

    @app.middleware("http")
    async def revisar_equipo(request, call_next):
        if not es_local(request):
            motivo = permiso_remoto(request) if Path(ruta_bd).exists() else "Sin base de datos"
            if motivo:
                return JSONResponse({"detail": motivo}, status_code=403)
        return await call_next(request)

    # Se registra después, así que se revisa antes que el permiso del equipo.
    @app.middleware("http")
    async def proteger(request, call_next):
        rechazo = proteccion.motivo_de_rechazo(request.method, request.headers)
        if rechazo:
            respuesta = JSONResponse({"detail": rechazo[1]}, status_code=rechazo[0])
        else:
            respuesta = await call_next(request)
        # La documentación de desarrollo carga archivos de internet.
        if not request.url.path.startswith(("/docs", "/redoc")):
            respuesta.headers.update(proteccion.CABECERAS)
        return respuesta

    def conexion():
        if not Path(ruta_bd).exists():
            raise HTTPException(503, "No existe la base de datos. Ejecuta: python3 -m app.cargar_datos")
        con = db.conectar(ruta_bd)
        try:
            yield con
        finally:
            con.close()

    def token_opcional(credencial: HTTPAuthorizationCredentials | None = Depends(bearer)):
        return credencial.credentials if credencial else None

    def usuario_opcional(token=Depends(token_opcional), con=Depends(conexion)):
        # Sin token es venta rápida; un token vencido sí es un error.
        return None if token is None else sesiones.usuario(con, token)

    def usuario_requerido(usuario=Depends(usuario_opcional)):
        if usuario is None:
            raise HTTPException(401, "Hay que entrar con PIN")
        return usuario

    def datos_caja(con):
        turno = ventas.caja_abierta(con)
        if turno is None:
            ultimo = con.execute("""SELECT contado FROM turnos WHERE cerrado_en IS NOT NULL
                                    ORDER BY id DESC LIMIT 1""").fetchone()
            return {"abierta": False, **({"ultimo_contado": pesos(ultimo[0])} if ultimo else {})}
        abrio = con.execute("SELECT nombre FROM usuarios WHERE id = ?",
                            (turno["usuario_id"],)).fetchone()[0]
        return {"abierta": True, "turno_id": turno["id"], "abrio": abrio,
                "abierto_en": turno["abierto_en"], "fondo_inicial": pesos(turno["fondo_inicial"])}

    def dueno_requerido(usuario=Depends(usuario_requerido)):
        if usuario["rol"] != "dueno":
            raise HTTPException(403, "Solo el dueño puede entrar aquí o hacer este cambio")
        return usuario

    @app.get("/api/configurar")
    def ver_configurar(con=Depends(conexion)):
        return {"necesaria": cuentas.falta_configurar(con)}

    @app.post("/api/configurar", status_code=201)
    def configurar(datos: PrimerUsuario, con=Depends(conexion)):
        return {"necesaria": False, "codigo": cuentas.configurar(con, datos)}

    @app.get("/api/tienda")
    def ver_tienda(con=Depends(conexion)):
        return tienda_datos.ver(con)

    @app.put("/api/tienda")
    def cambiar_tienda(datos: NombreTienda, usuario=Depends(dueno_requerido),
                       con=Depends(conexion)):
        with con:
            tienda_datos.guardar_nombre(con, datos.nombre)
        return tienda_datos.ver(con)

    @app.post("/api/tienda/codigo", status_code=201)
    def generar_codigo(datos: CodigoNuevo, usuario=Depends(dueno_requerido),
                       con=Depends(conexion)):
        revisar_pin_dueno(con, datos.pin_dueno)
        with con:
            return {"codigo": tienda_datos.nuevo_codigo(con)}

    @app.post("/api/recuperar")
    def recuperar(datos: RecuperarPin, con=Depends(conexion)):
        codigo = recuperacion.cambiar_pin(con, datos.codigo, datos.usuario_id, datos.pin)
        sesiones.cerrar_de(datos.usuario_id)
        sesiones.desbloquear(datos.usuario_id)
        return {"codigo": codigo}

    @app.get("/api/importar/plantilla")
    def plantilla_excel():
        return Response(importar.plantilla(), media_type=EXCEL, headers={
            "Content-Disposition": 'attachment; filename="plantilla-productos.xlsx"'})

    @app.post("/api/importar/revisar")
    def revisar_excel(archivo: bytes = Body(media_type="application/octet-stream"),
                      usuario=Depends(dueno_requerido), con=Depends(conexion)):
        return importar.revisar(con, archivo)

    @app.post("/api/importar", status_code=201)
    def importar_excel(archivo: bytes = Body(media_type="application/octet-stream"),
                       usuario=Depends(dueno_requerido), con=Depends(conexion)):
        return importar.importar(con, archivo, usuario)

    @app.get("/api/admin/usuarios")
    def ver_cuentas(usuario=Depends(dueno_requerido), con=Depends(conexion)):
        return cuentas.lista(con)

    @app.post("/api/admin/usuarios", status_code=201)
    def crear_cuenta(datos: UsuarioDatos, usuario=Depends(dueno_requerido),
                     con=Depends(conexion)):
        return cuentas.crear(con, datos)

    @app.put("/api/admin/usuarios/{usuario_id}")
    def editar_cuenta(usuario_id: int, datos: UsuarioDatos, usuario=Depends(dueno_requerido),
                      token=Depends(token_opcional), con=Depends(conexion)):
        resultado = cuentas.editar(con, usuario_id, datos)
        if datos.pin:
            sesiones.cerrar_de(usuario_id, menos=token)
        return resultado

    @app.get("/api/usuarios")
    def usuarios(con=Depends(conexion)):
        filas = con.execute("SELECT id, nombre, rol FROM usuarios WHERE activo = 1 ORDER BY id")
        return [dict(fila) for fila in filas]

    @app.post("/api/sesion")
    def entrar(datos: PinEntrada, con=Depends(conexion)):
        token, usuario = sesiones.entrar(con, datos.usuario_id, datos.pin)
        return {"token": token, "nombre": usuario["nombre"], "rol": usuario["rol"]}

    @app.delete("/api/sesion", status_code=204)
    def salir(token=Depends(token_opcional)):
        sesiones.salir(token)
        return Response(status_code=204)

    @app.get("/api/caja")
    def caja(con=Depends(conexion)):
        return datos_caja(con)

    @app.post("/api/caja/abrir", status_code=201)
    def abrir_caja(datos: AperturaCaja, usuario=Depends(usuario_requerido), con=Depends(conexion)):
        try:
            with con:
                con.execute("INSERT INTO turnos (usuario_id, fondo_inicial) VALUES (?, ?)",
                            (usuario["id"], a_centavos(datos.fondo_inicial)))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "La caja ya está abierta")
        return datos_caja(con)

    @app.get("/api/productos")
    def productos(q: str = "", rapidos: bool = False, con=Depends(conexion)):
        """Busca por código de barras, código corto o parte del nombre.

        Con `rapidos=true` devuelve los que tienen código corto (botones rápidos).
        """
        q = q.strip()
        base = "SELECT * FROM productos WHERE activo = 1"
        if rapidos:
            filas = con.execute(base + " AND codigo_corto IS NOT NULL ORDER BY codigo_corto").fetchall()
        else:
            filas = con.execute(base + " AND (codigo_barras = ? OR codigo_corto = ?)",
                                (q, q)).fetchall()
        if not filas and not rapidos:
            # Se compara en Python para que 'maiz' encuentre 'Maíz'.
            buscado = sin_acentos(q)
            filas = [f for f in con.execute(base + " ORDER BY nombre")
                     if buscado in sin_acentos(f["nombre"])][:30]
        return [ficha(con, f) for f in filas]

    @app.post("/api/ventas", status_code=201)
    def vender(datos: VentaNueva, usuario=Depends(usuario_opcional), con=Depends(conexion)):
        return ventas.detalle(con, ventas.registrar(con, datos, usuario))

    @app.get("/api/ventas/{venta_id}")
    def ver_venta(venta_id: int, usuario=Depends(usuario_requerido), con=Depends(conexion)):
        return ventas.detalle(con, venta_id)

    @app.get("/api/espera")
    def en_espera(con=Depends(conexion)):
        return espera.lista(con)

    @app.post("/api/espera", status_code=201)
    def poner_en_espera(datos: TicketEnEspera, usuario=Depends(usuario_opcional),
                        con=Depends(conexion)):
        return {"id": espera.guardar(con, datos, usuario)}

    @app.post("/api/espera/{venta_id}/retomar")
    def retomar(venta_id: int, usuario=Depends(usuario_opcional), con=Depends(conexion)):
        return espera.sacar(con, venta_id)

    @app.get("/api/clientes")
    def clientes(usuario=Depends(usuario_requerido), con=Depends(conexion)):
        return fiado.lista(con)

    @app.post("/api/clientes", status_code=201)
    def crear_cliente(datos: ClienteNuevo, usuario=Depends(usuario_requerido),
                      con=Depends(conexion)):
        return fiado.crear(con, datos, usuario)

    @app.get("/api/clientes/{cliente_id}")
    def ver_cliente(cliente_id: int, usuario=Depends(usuario_requerido), con=Depends(conexion)):
        return fiado.cuenta(con, cliente_id)

    @app.post("/api/clientes/{cliente_id}/abonos", status_code=201)
    def abonar(cliente_id: int, datos: Abono, usuario=Depends(usuario_requerido),
               con=Depends(conexion)):
        return fiado.abonar(con, cliente_id, datos, usuario)

    @app.get("/api/productos/{producto_id}")
    def producto(producto_id: int, con=Depends(conexion)):
        fila = con.execute("SELECT * FROM productos WHERE id = ? AND activo = 1",
                           (producto_id,)).fetchone()
        if fila is None:
            raise HTTPException(404, "No existe ese producto")
        return ficha(con, fila)

    @app.get("/api/corte")
    def ver_corte(usuario=Depends(usuario_requerido), con=Depends(conexion)):
        return cortes.corte(con)

    @app.get("/api/cortes")
    def cortes_anteriores(usuario=Depends(usuario_requerido), con=Depends(conexion)):
        return cortes.anteriores(con)

    @app.post("/api/caja/cerrar")
    def cerrar_caja(datos: CierreCaja, usuario=Depends(usuario_requerido), con=Depends(conexion)):
        return cortes.cerrar(con, datos)

    @app.get("/api/efectivo")
    def ver_efectivo(usuario=Depends(usuario_requerido), con=Depends(conexion)):
        return cortes.movimientos(con)

    @app.post("/api/efectivo", status_code=201)
    def mover_efectivo(datos: MovimientoEfectivo, usuario=Depends(usuario_requerido),
                       con=Depends(conexion)):
        if datos.motivo == "Retiro del dueño" and usuario["rol"] != "dueno":
            revisar_pin_dueno(con, datos.pin_dueno)
        return cortes.mover(con, datos, usuario)

    def revisar_pin_dueno(con, pin):
        if pin is None:
            raise HTTPException(403, "Hace falta el PIN del dueño")
        duenos = con.execute("SELECT id FROM usuarios WHERE rol = 'dueno' AND activo = 1").fetchall()
        for dueno in duenos:
            try:
                token, _ = sesiones.entrar(con, dueno["id"], pin)
            except HTTPException as error:
                if error.status_code != 401:
                    raise
                continue
            sesiones.salir(token)
            return
        # 403 y no 401: quien está atendiendo sigue con su sesión.
        raise HTTPException(403, "El PIN del dueño no es correcto")

    @app.get("/api/categorias")
    def categorias(usuario=Depends(usuario_requerido), con=Depends(conexion)):
        return inventario.categorias(con)

    @app.get("/api/inventario")
    def ver_inventario(usuario=Depends(usuario_requerido), con=Depends(conexion)):
        return inventario.lista(con)

    @app.get("/api/productos/{producto_id}/ficha")
    def ver_ficha(producto_id: int, usuario=Depends(usuario_requerido), con=Depends(conexion)):
        return inventario.ficha(con, producto_id)

    @app.get("/api/productos/{producto_id}/precios")
    def ver_historial(producto_id: int, usuario=Depends(usuario_requerido),
                      con=Depends(conexion)):
        return inventario.historial(con, producto_id)

    # Cualquiera puede dar de alta lo que llega; cambiar lo que ya existe es del dueño.
    @app.post("/api/productos", status_code=201)
    def crear_producto(datos: ProductoDatos, usuario=Depends(usuario_requerido),
                       con=Depends(conexion)):
        return inventario.guardar_producto(con, datos, usuario)

    @app.put("/api/productos/{producto_id}")
    def editar_producto(producto_id: int, datos: ProductoDatos, usuario=Depends(dueno_requerido),
                        con=Depends(conexion)):
        return inventario.guardar_producto(con, datos, usuario, producto_id)

    @app.delete("/api/productos/{producto_id}", status_code=204)
    def baja_producto(producto_id: int, usuario=Depends(dueno_requerido), con=Depends(conexion)):
        inventario.dar_de_baja(con, producto_id)
        return Response(status_code=204)

    @app.post("/api/entradas", status_code=201)
    def entrada(datos: EntradaMercancia, usuario=Depends(usuario_requerido),
                con=Depends(conexion)):
        return inventario.registrar_entrada(con, datos, usuario)

    @app.post("/api/inventario/ajuste", status_code=201)
    def ajuste(datos: Ajuste, usuario=Depends(usuario_requerido), con=Depends(conexion)):
        return inventario.ajustar(con, datos, usuario)

    @app.post("/api/precios")
    def precios(datos: CambiosPrecio, usuario=Depends(dueno_requerido), con=Depends(conexion)):
        return inventario.cambiar_precios(con, datos, usuario)

    @app.get("/api/tickets")
    def tickets_del_dia(usuario=Depends(usuario_requerido), con=Depends(conexion)):
        return devoluciones.del_dia(con)

    @app.get("/api/tickets/{venta_id}")
    def ver_ticket(venta_id: int, usuario=Depends(usuario_requerido), con=Depends(conexion)):
        return devoluciones.ticket(con, venta_id)

    @app.post("/api/devoluciones", status_code=201)
    def devolver(datos: Devolucion, usuario=Depends(usuario_requerido), con=Depends(conexion)):
        return devoluciones.devolver(con, datos, usuario)

    @app.post("/api/tickets/{venta_id}/cancelar")
    def cancelar_ticket(venta_id: int, datos: Cancelacion, usuario=Depends(usuario_requerido),
                        con=Depends(conexion)):
        if usuario["rol"] != "dueno":
            revisar_pin_dueno(con, datos.pin_dueno)
        return devoluciones.cancelar(con, venta_id, usuario)

    @app.get("/api/resumen")
    def ver_resumen(usuario=Depends(dueno_requerido), con=Depends(conexion)):
        return resumen.semana(con)

    @app.get("/api/telegram")
    def ver_telegram(usuario=Depends(dueno_requerido), con=Depends(conexion)):
        return telegram.estado(con)

    @app.put("/api/telegram/clave")
    def clave_telegram(datos: TelegramClave, usuario=Depends(dueno_requerido),
                       con=Depends(conexion)):
        return telegram.guardar_clave(con, datos.clave)

    @app.get("/api/telegram/chats")
    def chats_telegram(usuario=Depends(dueno_requerido), con=Depends(conexion)):
        return telegram.chats(con)

    @app.put("/api/telegram/chat")
    def chat_telegram(datos: TelegramChat, usuario=Depends(dueno_requerido),
                      con=Depends(conexion)):
        return telegram.elegir_chat(con, datos.chat_id)

    @app.post("/api/telegram/enviar")
    def enviar_telegram(usuario=Depends(dueno_requerido), con=Depends(conexion)):
        return telegram.enviar(con)

    @app.delete("/api/telegram", status_code=204)
    def quitar_telegram(usuario=Depends(dueno_requerido), con=Depends(conexion)):
        telegram.olvidar(con)
        return Response(status_code=204)

    @app.get("/api/respaldo")
    def ver_respaldo(usuario=Depends(dueno_requerido), con=Depends(conexion)):
        return respaldo.ver(con)

    @app.put("/api/respaldo")
    def ajustar_respaldo(datos: RespaldoAjustes, usuario=Depends(dueno_requerido),
                         con=Depends(conexion)):
        return respaldo.configurar(con, datos.hora, datos.dias, datos.usb, datos.nube)

    @app.post("/api/respaldo", status_code=201)
    def respaldar_ahora(usuario=Depends(dueno_requerido), con=Depends(conexion)):
        return respaldo.respaldar(con)

    @app.post("/api/respaldo/restaurar")
    def restaurar_respaldo(datos: Restauracion, usuario=Depends(dueno_requerido),
                           con=Depends(conexion)):
        revisar_pin_dueno(con, datos.pin_dueno)
        return respaldo.restaurar(con, datos.nombre)

    @app.get("/api/notas")
    def ver_notas(usuario=Depends(usuario_requerido), con=Depends(conexion)):
        return notas.ver(con)

    @app.post("/api/notas", status_code=201)
    def agregar_nota(datos: NotaNueva, usuario=Depends(usuario_requerido),
                     con=Depends(conexion)):
        return notas.agregar(con, datos.texto, usuario)

    @app.put("/api/notas/{nota_id}")
    def marcar_nota(nota_id: int, datos: NotaEstado, usuario=Depends(usuario_requerido),
                    con=Depends(conexion)):
        return notas.marcar(con, nota_id, datos.hecha)

    @app.get("/api/equipo")
    def este_equipo(request: Request, con=Depends(conexion)):
        local = es_local(request)
        return {"local": local,
                "vinculado": local or equipos.reconoce(con, request.cookies.get("equipo"))}

    @app.post("/api/vincular", status_code=201)
    def vincular(datos: Vincular, response: Response, con=Depends(conexion)):
        clave = vinculacion.vincular(con, datos.codigo, datos.nombre)
        response.set_cookie("equipo", clave, max_age=5 * 365 * 86400,
                            httponly=True, samesite="strict")
        return {"vinculado": True}

    def ver_red(con):
        activa = equipos.red_activa(con)
        # `en_red` lo pone el programa instalado al arrancar; en desarrollo no se sabe.
        en_red = getattr(app.state, "en_red", None)
        return {"activa": activa, "reiniciar": en_red is not None and en_red != activa,
                "direcciones": equipos.direcciones(), "equipos": equipos.lista(con)}

    @app.get("/api/equipos")
    def ver_equipos(usuario=Depends(dueno_requerido), con=Depends(conexion)):
        return ver_red(con)

    @app.put("/api/red")
    def cambiar_red(datos: Red, usuario=Depends(dueno_requerido), con=Depends(conexion)):
        equipos.activar_red(con, datos.activa)
        return ver_red(con)

    @app.post("/api/equipos/codigo", status_code=201)
    def codigo_de_equipo(usuario=Depends(dueno_requerido)):
        return {"codigo": vinculacion.nuevo_codigo(), "minutos": equipos.MINUTOS_CODIGO}

    @app.delete("/api/equipos/{equipo_id}")
    def quitar_equipo(equipo_id: int, usuario=Depends(dueno_requerido), con=Depends(conexion)):
        equipos.quitar(con, equipo_id)
        return ver_red(con)

    # Las pantallas. Va al final para no tapar las rutas /api.
    app.mount("/", StaticFiles(directory=PANTALLAS, html=True), name="pantallas")
    return app


def ficha(con, f):
    return {
        "id": f["id"], "nombre": f["nombre"], "unidad": f["unidad"],
        "codigo_barras": f["codigo_barras"], "codigo_corto": f["codigo_corto"],
        "precio": pesos(f["precio"]), "existencia": cantidad(f["existencia"]),
        "mayoreo": [{"desde": cantidad(n["desde"]), "precio": pesos(n["precio"])}
                    for n in ventas.mayoreo(con, f["id"])],
    }


def sin_acentos(texto):
    return texto.casefold().translate(str.maketrans("áéíóúüñ", "aeiouun"))


app = crear_app()
