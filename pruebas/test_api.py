import io
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from unittest import mock

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from app import cargar_datos, db, importar, respaldo, telegram
from app.main import crear_app


class ApiTest(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.ruta = Path(carpeta.name) / "prueba.db"
        con = db.conectar(self.ruta)
        db.crear_esquema(con)
        with con:
            cargar_datos.cargar(con)
        con.close()
        self.app = crear_app(self.ruta)
        self.api = TestClient(self.app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))
        self.addCleanup(self.api.close)

    def entrar(self, usuario=2, pin="2222"):
        r = self.api.post("/api/sesion", json={"usuario_id": usuario, "pin": pin})
        self.assertEqual(r.status_code, 200, r.text)
        return {"Authorization": f"Bearer {r.json()['token']}"}

    def abrir(self):
        sesion = self.entrar()
        r = self.api.post("/api/caja/abrir", json={"fondo_inicial": "500"}, headers=sesion)
        self.assertEqual(r.status_code, 201, r.text)
        return sesion

    def producto(self, q):
        return self.api.get("/api/productos", params={"q": q}).json()[0]

    def vender(self, lineas, sesion=None, **extra):
        datos = {"lineas": lineas, "metodo": "efectivo", **extra}
        return self.api.post("/api/ventas", json=datos, headers=sesion or {})

    def test_pin_incorrecto_y_bloqueo(self):
        malo = {"usuario_id": 2, "pin": "0000"}
        for _ in range(5):
            self.assertEqual(self.api.post("/api/sesion", json=malo).status_code, 401)
        bueno = {"usuario_id": 2, "pin": "2222"}
        self.assertEqual(self.api.post("/api/sesion", json=bueno).status_code, 429)

    def test_caja_solo_se_abre_una_vez(self):
        self.assertEqual(self.api.get("/api/caja").json(), {"abierta": False})
        sesion = self.abrir()
        self.assertEqual(self.api.get("/api/caja").json()["fondo_inicial"], "500.00")
        r = self.api.post("/api/caja/abrir", json={"fondo_inicial": "1"}, headers=sesion)
        self.assertEqual(r.status_code, 409)

    def test_busqueda(self):
        self.assertEqual(self.producto("101")["nombre"], "Jitomate")
        self.assertEqual(self.producto("maiz de la")["nombre"], "Maíz de la casa")

    def test_botones_rapidos_y_pantallas(self):
        rapidos = self.api.get("/api/productos", params={"rapidos": True}).json()
        self.assertEqual(rapidos[0]["codigo_corto"], "101")
        self.assertTrue(all(p["codigo_corto"] for p in rapidos))
        for ruta in ("/", "/app.js", "/fiado.js", "/caja.js", "/inventario.js", "/devoluciones.js", "/dashboard.js", "/ajustes.js", "/notas.js", "/usuarios.js", "/tienda.js", "/equipos.js",
                     "/estilos.css",
                     "/fuentes/inter-latin-400-normal.woff2"):
            self.assertEqual(self.api.get(ruta).status_code, 200, ruta)

    def test_no_se_vende_con_caja_cerrada(self):
        r = self.vender([{"producto_id": 1, "cantidad": "1"}])
        self.assertEqual(r.status_code, 409)

    def test_venta_con_kilos_cambio_e_inventario(self):
        sesion = self.abrir()
        jitomate = self.producto("101")
        r = self.vender([{"producto_id": jitomate["id"], "cantidad": "1.250"}], sesion,
                        recibido="50")
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual((r.json()["total"], r.json()["cambio"]), ("35.00", "15.00"))
        self.assertEqual(r.json()["cajero"], "Rosa")
        self.assertEqual(self.producto("101")["existencia"], "1.750")

    def test_mayoreo_suma_las_lineas(self):
        sesion = self.abrir()
        coca = self.producto("Coca-Cola 600")["id"]
        r = self.vender([{"producto_id": coca, "cantidad": "6"},
                         {"producto_id": coca, "cantidad": "6"}], sesion)
        self.assertEqual(r.json()["total"], "216.00")
        self.assertEqual(r.json()["lineas"][0]["tipo_precio"], "mayoreo")

    def test_precio_especial_pide_pin(self):
        sesion = self.abrir()
        linea = [{"producto_id": self.producto("101")["id"], "cantidad": "1",
                  "precio_especial": "20"}]
        self.assertEqual(self.vender(linea).status_code, 403)
        self.assertEqual(self.vender(linea, sesion).json()["total"], "20.00")
        self.assertEqual(self.producto("101")["precio"], "28.00")

    def test_venta_rapida(self):
        self.abrir()
        r = self.vender([{"producto_id": self.producto("101")["id"], "cantidad": "1"}])
        self.assertEqual(r.json()["cajero"], "Venta rápida")

    def test_una_venta_con_error_no_guarda_nada(self):
        sesion = self.abrir()
        antes = self.producto("101")["existencia"]
        r = self.vender([{"producto_id": self.producto("101")["id"], "cantidad": "1"},
                         {"producto_id": 99999, "cantidad": "1"}], sesion)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.producto("101")["existencia"], antes)

    def test_dinero_insuficiente_y_piezas_partidas(self):
        sesion = self.abrir()
        arroz = self.producto("Arroz")["id"]
        self.assertEqual(self.vender([{"producto_id": arroz, "cantidad": "1"}], sesion,
                                     recibido="10").status_code, 422)
        self.assertEqual(self.vender([{"producto_id": arroz, "cantidad": "1.5"}],
                                     sesion).status_code, 422)

    def test_espera_no_mueve_inventario_y_se_retoma_una_vez(self):
        sesion = self.abrir()
        jitomate = self.producto("101")
        linea = {"producto_id": jitomate["id"], "cantidad": "1.250", "precio_especial": "20"}
        self.assertEqual(self.api.post("/api/espera", json={"lineas": [linea]}).status_code, 403)
        r = self.api.post("/api/espera", json={"lineas": [linea]}, headers=sesion)
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(self.api.get("/api/espera").json()[0]["total"], "25.00")
        self.assertEqual(self.producto("101")["existencia"], jitomate["existencia"])
        ruta = f"/api/espera/{r.json()['id']}/retomar"
        lineas = self.api.post(ruta, headers=sesion).json()
        self.assertEqual(lineas[0]["precio_especial"], "20.00")
        self.assertEqual(self.api.post(ruta, headers=sesion).status_code, 404)
        self.assertEqual(self.api.get("/api/espera").json(), [])

    def test_fiado_limite_y_abonos(self):
        sesion = self.abrir()
        r = self.api.post("/api/clientes", json={"nombre": "Lupe", "limite": "50"}, headers=sesion)
        self.assertEqual(r.status_code, 201, r.text)
        cliente = r.json()["id"]
        alta = self.api.get(f"/api/clientes/{cliente}", headers=sesion).json()["alta"]
        self.assertEqual(alta["por"], "Rosa")
        lineas = [{"producto_id": self.producto("101")["id"], "cantidad": "1"}]
        fiado = {"metodo": "fiado", "cliente_id": cliente}
        self.assertEqual(self.vender(lineas, **fiado).status_code, 403)
        self.assertEqual(self.vender(lineas, sesion, **fiado).json()["saldo_cliente"], "28.00")
        self.assertEqual(self.vender(lineas, sesion, **fiado).status_code, 403)  # pasa el límite
        dueno = self.entrar(1, "1111")
        self.assertEqual(self.vender(lineas, dueno, **fiado).status_code, 201)

        abonos = f"/api/clientes/{cliente}/abonos"
        mucho = {"monto": "100", "metodo": "efectivo"}
        self.assertEqual(self.api.post(abonos, json=mucho, headers=sesion).status_code, 422)
        r = self.api.post(abonos, json={"monto": "40", "metodo": "efectivo"}, headers=sesion)
        self.assertEqual(r.json()["saldo"], "16.00")
        self.assertEqual(len(r.json()["movimientos"]), 3)

    def test_base_anterior_recibe_las_columnas_nuevas(self):
        con = db.conectar(self.ruta)
        with con:
            con.execute("ALTER TABLE clientes DROP COLUMN creado_en")
            con.execute("INSERT INTO clientes (nombre, limite) VALUES ('Antiguo', 100)")
        con.close()
        self.api = TestClient(crear_app(self.ruta), base_url="http://127.0.0.1", client=("127.0.0.1", 50000))
        self.addCleanup(self.api.close)
        sesion = self.entrar()
        cliente = self.api.get("/api/clientes", headers=sesion).json()[0]
        cuenta = self.api.get(f"/api/clientes/{cliente['id']}", headers=sesion).json()
        self.assertIsNone(cuenta["alta"])

    def test_efectivo_y_corte_de_caja(self):
        sesion = self.abrir()  # fondo de 500
        jitomate = [{"producto_id": self.producto("101")["id"], "cantidad": "1"}]
        self.vender(jitomate, sesion)
        self.vender(jitomate, metodo="tarjeta")
        salida = {"tipo": "salida", "monto": "100", "motivo": "Pago a proveedor"}
        self.assertEqual(self.api.post("/api/efectivo", json=salida, headers=sesion).status_code, 201)

        retiro = {**salida, "motivo": "Retiro del dueño"}
        for extra in ({}, {"pin_dueno": "0000"}):
            r = self.api.post("/api/efectivo", json={**retiro, **extra}, headers=sesion)
            self.assertEqual(r.status_code, 403)
        r = self.api.post("/api/efectivo", json={**retiro, "pin_dueno": "1111"}, headers=sesion)
        self.assertEqual(r.json()["salidas"], "200.00")
        self.assertEqual(r.json()["movimientos"][0]["quien"], "Rosa")

        corte = self.api.get("/api/corte", headers=sesion).json()
        self.assertEqual(corte["debe_haber"], "328.00")
        self.assertEqual(corte["total_vendido"], "56.00")
        cierre = {"turno_id": corte["turno_id"], "contado": "320"}
        r = self.api.post("/api/caja/cerrar", json=cierre, headers=sesion)
        self.assertEqual(r.json()["diferencia"], "-8.00")
        self.assertEqual(self.api.get("/api/caja").json(),
                         {"abierta": False, "ultimo_contado": "320.00"})
        self.assertEqual(self.vender(jitomate, sesion).status_code, 409)
        self.assertEqual(self.api.post("/api/caja/cerrar", json=cierre,
                                       headers=sesion).status_code, 409)
        self.assertEqual(len(self.api.get("/api/cortes", headers=sesion).json()), 1)

    def test_producto_nuevo_entrada_y_permisos(self):
        rosa, dueno = self.entrar(), self.entrar(1, "1111")
        datos = {"nombre": "Galleta de prueba", "categoria": "Galletas", "unidad": "pieza",
                 "codigo_barras": "750000000001", "precio": "10", "costo": "7", "minimo": "5",
                 "presentaciones": [{"nombre": "Caja", "cantidad": "24", "costo": "150"}],
                 "mayoreo": [{"desde": "12", "precio": "9"}]}
        r = self.api.post("/api/productos", json=datos, headers=rosa)
        self.assertEqual(r.status_code, 201, r.text)
        producto = r.json()["id"]
        repetido = {**datos, "nombre": "Otra"}
        self.assertEqual(self.api.post("/api/productos", json=repetido, headers=rosa).status_code, 409)
        self.assertEqual(self.producto("750000000001")["mayoreo"][0]["precio"], "9.00")

        linea = {"producto_id": producto, "cantidad": "29", "costo": "6.25"}
        r = self.api.post("/api/entradas", json={"lineas": [linea]}, headers=rosa)
        self.assertEqual(r.json()["costo_total"], "181.25")
        con_precio = {"lineas": [{**linea, "precio": "11"}]}
        self.assertEqual(self.api.post("/api/entradas", json=con_precio, headers=rosa).status_code, 403)
        ficha = f"/api/productos/{producto}/ficha"
        self.assertEqual(self.api.get(ficha, headers=rosa).json()["existencia"], "29")

        ruta = f"/api/productos/{producto}"
        self.assertEqual(self.api.put(ruta, json=datos, headers=rosa).status_code, 403)
        cambio = {"cambios": [{"producto_id": producto, "precio": "12"}]}
        self.assertEqual(self.api.post("/api/precios", json=cambio, headers=rosa).status_code, 403)
        self.assertEqual(self.api.post("/api/precios", json=cambio, headers=dueno).status_code, 200)
        historial = self.api.get(ruta + "/precios", headers=rosa).json()
        self.assertEqual((historial[0]["anterior"], historial[0]["precio"]), ("10.00", "12.00"))

        ajuste = {"producto_id": producto, "tipo": "merma", "cantidad": "4"}
        r = self.api.post("/api/inventario/ajuste", json=ajuste, headers=rosa)
        self.assertEqual(r.json()["existencia"], "25")
        conteo = {**ajuste, "tipo": "ajuste", "cantidad": "2"}
        self.api.post("/api/inventario/ajuste", json=conteo, headers=rosa)
        lista = self.api.get("/api/inventario", headers=rosa).json()
        self.assertEqual(next(p for p in lista if p["id"] == producto)["estado"], "Crítico")

        self.assertEqual(self.api.delete(ruta, headers=dueno).status_code, 204)
        self.assertEqual(self.api.get(ficha, headers=rosa).status_code, 404)

    def test_devolucion_por_partes_merma_y_fiado(self):
        sesion = self.abrir()
        cliente = self.api.post("/api/clientes", json={"nombre": "Lupe", "limite": "500"},
                                headers=sesion).json()["id"]
        jitomate = self.producto("101")
        venta = self.vender([{"producto_id": jitomate["id"], "cantidad": "1.001"}], sesion,
                            metodo="fiado", cliente_id=cliente).json()
        ticket = self.api.get(f"/api/tickets/{venta['id']}", headers=sesion).json()
        linea = ticket["lineas"][0]["venta_linea_id"]

        def devolver(cuanto, destino="anaquel"):
            return self.api.post("/api/devoluciones", headers=sesion, json={
                "venta_id": venta["id"], "motivo": "Otro",
                "lineas": [{"venta_linea_id": linea, "cantidad": cuanto, "destino": destino}]})

        a = devolver("0.500").json()["total"]
        antes = self.producto("101")["existencia"]
        b = devolver("0.501", "merma").json()["total"]
        self.assertEqual(f"{float(a) + float(b):.2f}", venta["total"])
        self.assertEqual(self.producto("101")["existencia"], antes)  # la merma no regresa
        self.assertEqual(devolver("0.001").status_code, 422)
        cuenta = self.api.get(f"/api/clientes/{cliente}", headers=sesion).json()
        self.assertEqual(cuenta["saldo"], "0.00")
        self.assertEqual(len(cuenta["movimientos"]), 3)

    def test_cancelar_ticket_pide_pin_del_dueno(self):
        sesion = self.abrir()
        antes = self.producto("101")["existencia"]
        venta = self.vender([{"producto_id": self.producto("101")["id"], "cantidad": "1"}], sesion).json()
        ruta = f"/api/tickets/{venta['id']}/cancelar"
        self.assertEqual(self.api.post(ruta, json={}, headers=sesion).status_code, 403)
        r = self.api.post(ruta, json={"pin_dueno": "1111"}, headers=sesion)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.producto("101")["existencia"], antes)
        corte = self.api.get("/api/corte", headers=sesion).json()
        self.assertEqual(corte["debe_haber"], "500.00")
        self.assertEqual(self.api.post(ruta, json={"pin_dueno": "1111"},
                                       headers=sesion).status_code, 409)

    def test_resumen_de_la_semana(self):
        self.assertEqual(self.api.get("/api/resumen", headers=self.abrir()).status_code, 403)
        dueno = self.entrar(1, "1111")
        antes = self.api.get("/api/resumen", headers=dueno).json()
        jabon = self.producto("Jabón de barra")
        venta = self.vender([{"producto_id": jabon["id"], "cantidad": "2"}], dueno).json()
        linea = self.api.get(f"/api/tickets/{venta['id']}", headers=dueno).json()["lineas"][0]
        self.api.post("/api/devoluciones", headers=dueno, json={
            "venta_id": venta["id"], "motivo": "Otro", "lineas": [
                {"venta_linea_id": linea["venta_linea_id"], "cantidad": "1", "destino": "anaquel"}]})

        r = self.api.get("/api/resumen", headers=dueno).json()
        self.assertEqual((r["tickets"], r["total"], r["cambio"]), (1, "28.00", None))
        self.assertEqual(r["mas_vendidos"][0], {"nombre": "Jabón de barra 400 g",
                                                "unidad": "pieza", "cantidad": "1"})
        self.assertEqual(len(r["compras"]), len(antes["compras"]))
        fila = next(f for f in r["compras"] if f["nombre"] == "Jabón de barra 400 g")
        # Hay 1, el mínimo es 8 y se vendió 1: faltan 8, menos que la caja chica.
        self.assertEqual((fila["comprar"], fila["costo"]), ("1 × caja chica (20)", "430.00"))
        self.assertEqual(r["compras"][0]["urgencia"], "Urgente")
        self.assertIn("Jabón de barra 400 g: quedan 1", r["mensaje"])

    def test_telegram(self):
        enviados = []

        def falso(clave, metodo, datos=None):
            if metodo == "getMe":
                return {"username": "tienda_bot"}
            if metodo == "getUpdates":
                return [{"message": {"chat": {"id": -5, "title": "Familia"}}}]
            enviados.append(datos["text"])

        dueno = self.entrar(1, "1111")
        clave = "123456:" + "A" * 35
        self.assertEqual(self.api.get("/api/telegram", headers=self.entrar()).status_code, 403)
        with mock.patch.object(telegram, "llamar", falso):
            self.assertEqual(self.api.post("/api/telegram/enviar", headers=dueno).status_code, 409)
            r = self.api.put("/api/telegram/clave", headers=dueno, json={"clave": "mal"})
            self.assertEqual(r.status_code, 400)
            r = self.api.put("/api/telegram/clave", headers=dueno, json={"clave": clave})
            self.assertNotIn(clave, r.text)
            r = self.api.put("/api/telegram/chat", headers=dueno, json={"chat_id": -5})
            self.assertEqual(r.json()["chat"], "Familia")

            # Jueves no toca; viernes en la tarde sí, y una sola vez.
            self.assertFalse(telegram.revisar(self.ruta, datetime(2026, 12, 24, 18, 5)))
            self.assertTrue(telegram.revisar(self.ruta, datetime(2026, 12, 25, 18, 0)))
            self.assertFalse(telegram.revisar(self.ruta, datetime(2026, 12, 25, 18, 1)))
            self.assertIn("sábado 26/12", enviados[-1])
        self.assertEqual(self.api.delete("/api/telegram", headers=dueno).status_code, 204)
        self.assertIsNone(self.api.get("/api/telegram", headers=dueno).json()["bot"])

    def test_cuando_toca_el_aviso(self):
        viejo = "2026-12-18T18:00:00"
        self.assertFalse(telegram.toca_enviar(datetime(2026, 12, 25, 17, 59), viejo))
        self.assertTrue(telegram.toca_enviar(datetime(2026, 12, 26, 11, 0), viejo))
        self.assertFalse(telegram.toca_enviar(datetime(2026, 12, 26, 12, 0), viejo))
        self.assertEqual(telegram.partir("uno\ndos\ntres", 7), ["uno\ndos", "tres"])

    def test_respaldo_y_restauracion(self):
        dueno = self.entrar(1, "1111")
        usb = self.ruta.parent / "usb"
        self.assertEqual(self.api.get("/api/respaldo", headers=self.entrar()).status_code, 403)
        ajustes = {"hora": 23, "dias": 30, "usb": str(usb), "nube": ""}
        self.assertEqual(self.api.put("/api/respaldo", headers=dueno, json=ajustes).status_code, 400)
        usb.mkdir()
        self.api.put("/api/respaldo", headers=dueno, json=ajustes)
        con = db.conectar(self.ruta)
        with con:
            con.execute("INSERT INTO configuracion VALUES ('telegram_token', 'secreto-del-bot')")
        con.close()

        r = self.api.post("/api/respaldo", headers=dueno).json()
        self.assertEqual(r["resultado"], {"Esta computadora": "Correcto", "Memoria USB": "Correcto"})
        nombre = r["copias"][0]["nombre"]
        self.assertNotIn(b"secreto-del-bot", (usb / nombre).read_bytes())

        jabon = self.producto("Jabón de barra")
        self.abrir()
        self.vender([{"producto_id": jabon["id"], "cantidad": "1"}], dueno)
        pedido = {"nombre": nombre, "pin_dueno": "0000"}
        r = self.api.post("/api/respaldo/restaurar", headers=dueno, json=pedido)
        self.assertEqual(r.status_code, 403)
        r = self.api.post("/api/respaldo/restaurar", headers=dueno, json={**pedido, "pin_dueno": "1111"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.producto("Jabón de barra")["existencia"], jabon["existencia"])
        self.assertEqual(r.json()["usb"], str(usb))
        self.assertEqual(len(list((self.ruta.parent / "respaldos").glob("antes-de-restaurar-*.db"))), 1)
        con = db.conectar(self.ruta)
        self.assertEqual(con.execute("SELECT valor FROM configuracion WHERE clave = 'telegram_token'")
                         .fetchone()[0], "secreto-del-bot")
        con.close()

    def test_respaldo_programado_y_copias_viejas(self):
        self.assertTrue(respaldo.revisar(self.ruta, datetime(2026, 11, 1, 23, 0)))
        self.assertFalse(respaldo.revisar(self.ruta, datetime(2026, 11, 2, 22, 59)))
        self.assertTrue(respaldo.revisar(self.ruta, datetime(2026, 12, 20, 8, 0)))
        copias = [a.name for a in (self.ruta.parent / "respaldos").glob("tienda-*.db")]
        self.assertEqual(copias, ["tienda-2026-12-20_080000.db"])

    def test_notas_en_la_lista_de_compras(self):
        self.assertEqual(self.api.get("/api/notas").status_code, 401)
        vendedor, dueno = self.entrar(), self.entrar(1, "1111")
        r = self.api.post("/api/notas", headers=vendedor, json={"texto": "  buscar\n galletas  "})
        nota = r.json()["pendientes"][0]
        self.assertEqual((nota["texto"], nota["por"]), ("buscar galletas", "Rosa"))
        mensaje = self.api.get("/api/resumen", headers=dueno).json()["mensaje"]
        self.assertTrue(mensaje.endswith("NOTAS\n- buscar galletas"), mensaje)

        r = self.api.put(f"/api/notas/{nota['id']}", headers=vendedor, json={"hecha": True}).json()
        self.assertEqual((r["pendientes"], r["hechas"][0]["texto"]), ([], "buscar galletas"))
        self.assertNotIn("NOTAS", self.api.get("/api/resumen", headers=dueno).json()["mensaje"])
        r = self.api.put(f"/api/notas/{nota['id']}", headers=vendedor, json={"hecha": False}).json()
        self.assertEqual(len(r["pendientes"]), 1)

    def test_base_anterior_recibe_la_tabla_de_notas(self):
        con = db.conectar(self.ruta)
        con.execute("DROP TABLE notas")
        db.actualizar_esquema(con)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM notas").fetchone()[0], 0)
        con.close()

    def test_primer_arranque(self):
        ruta = self.ruta.parent / "vacia.db"
        con = db.conectar(ruta)
        db.crear_esquema(con)
        con.close()
        with TestClient(crear_app(ruta), base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as api:
            self.assertTrue(api.get("/api/configurar").json()["necesaria"])
            datos = {"nombre": " Ana ", "pin": "4321", "ejemplos": False}
            self.assertEqual(api.post("/api/configurar", json=datos).status_code, 201)
            self.assertEqual(api.post("/api/configurar", json=datos).status_code, 409)
            self.assertEqual(api.get("/api/usuarios").json(), [{"id": 1, "nombre": "Ana", "rol": "dueno"}])
            self.assertEqual(api.get("/api/productos", params={"rapidos": True}).json(), [])

    def test_administrar_usuarios(self):
        dueno, vendedor = self.entrar(1, "1111"), self.entrar()
        self.assertEqual(self.api.get("/api/admin/usuarios", headers=vendedor).status_code, 403)
        nuevo = {"nombre": "Beto", "rol": "vendedor", "pin": "6666"}
        r = self.api.post("/api/admin/usuarios", headers=dueno, json=nuevo)
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(self.api.post("/api/admin/usuarios", headers=dueno, json=nuevo).status_code, 409)

        rosa = {"nombre": "Rosa", "rol": "vendedor", "pin": "9999"}
        self.api.put("/api/admin/usuarios/2", headers=dueno, json=rosa)
        self.assertEqual(self.api.get("/api/notas", headers=vendedor).status_code, 401)
        vendedor = self.entrar(2, "9999")
        self.api.put("/api/admin/usuarios/2", headers=dueno, json={**rosa, "pin": None, "activo": False})
        self.assertEqual(self.api.get("/api/notas", headers=vendedor).status_code, 401)

        yo = {"nombre": "Don Pedro", "rol": "vendedor", "activo": True}
        self.assertEqual(self.api.put("/api/admin/usuarios/1", headers=dueno, json=yo).status_code, 409)
        self.assertEqual(self.api.get("/api/admin/usuarios", headers=dueno).status_code, 200)

    def excel(self, *filas):
        libro = load_workbook(io.BytesIO(importar.plantilla()))
        for fila in filas:
            libro["Productos"].append(fila)
        salida = io.BytesIO()
        libro.save(salida)
        return salida.getvalue()

    def test_importar_desde_excel(self):
        dueno = self.entrar(1, "1111")
        def mandar(ruta, archivo, sesion=dueno):
            return self.api.post(ruta, content=archivo,
                                 headers={**sesion, "Content-Type": "application/octet-stream"})

        # La plantilla trae formato en 1000 renglones; el texto se escribe desde el segundo.
        libro = load_workbook(io.BytesIO(importar.plantilla()))
        hoja = libro["Productos"]
        datos = [["Galletas de avena", "Galletas", "Pieza", 22.5, 17, 6, 12, "7501000000001", None],
                 ["Nuez", "Semillas", "kg", "$180", None, 1, 2.5, None, "901"],
                 ["Jabón de barra 400 g", "Limpieza", "pieza", 30]]
        for f, fila in enumerate(datos, start=2):
            for c, valor in enumerate(fila, start=1):
                hoja.cell(f, c, valor)
        salida = io.BytesIO()
        libro.save(salida)
        archivo = salida.getvalue()

        self.assertEqual(mandar("/api/importar", archivo, self.entrar()).status_code, 403)
        r = mandar("/api/importar/revisar", archivo).json()
        self.assertEqual((r["nuevos"], r["existentes"], r["errores"]),
                         (["Galletas de avena", "Nuez"], ["Jabón de barra 400 g"], []))
        self.assertEqual(mandar("/api/importar", archivo).json(), {"importados": 2, "omitidos": 1})
        self.assertEqual(self.producto("901")["existencia"], "2.500")
        self.assertEqual(self.producto("7501000000001")["precio"], "22.50")

        hoja.cell(2, 3, "litro")
        hoja.cell(3, 1, "Otro nuevo")
        hoja.cell(3, 9, "902")
        salida = io.BytesIO()
        libro.save(salida)
        r = mandar("/api/importar/revisar", salida.getvalue()).json()
        self.assertEqual([e["fila"] for e in r["errores"]], [2])
        self.assertEqual(mandar("/api/importar", salida.getvalue()).status_code, 422)
        self.assertEqual(self.api.get("/api/productos", params={"q": "902"}).json(), [])
        self.assertEqual(mandar("/api/importar", b"no es excel").status_code, 422)
        otro = Workbook()
        otro.active.append(["Producto"])
        salida = io.BytesIO()
        otro.save(salida)
        self.assertEqual(mandar("/api/importar", salida.getvalue()).status_code, 422)

    def test_nombre_y_codigo_de_recuperacion(self):
        dueno = self.entrar(1, "1111")
        self.api.put("/api/tienda", headers=dueno, json={"nombre": "La Esquina"})
        self.assertEqual(self.api.get("/api/tienda").json(), {"nombre": "La Esquina", "con_codigo": False})
        self.assertTrue(self.api.get("/api/resumen", headers=dueno).json()["mensaje"].startswith("La Esquina\n"))
        codigo = self.api.post("/api/tienda/codigo", headers=dueno, json={"pin_dueno": "1111"}).json()["codigo"]

        pedido = {"codigo": "AAAA-AAAA-AAAA", "usuario_id": 1, "pin": "7777"}
        self.assertEqual(self.api.post("/api/recuperar", json=pedido).status_code, 403)
        pedido["codigo"] = codigo.lower().replace("-", " ")
        self.assertEqual(self.api.post("/api/recuperar", json={**pedido, "usuario_id": 2}).status_code, 404)
        r = self.api.post("/api/recuperar", json=pedido)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotEqual(r.json()["codigo"], codigo)
        self.entrar(1, "7777")
        self.assertEqual(self.api.get("/api/resumen", headers=dueno).status_code, 401)
        self.assertEqual(self.api.post("/api/recuperar", json=pedido).status_code, 403)

    def test_otra_caja_en_la_red(self):
        dueno = self.entrar(1, "1111")
        otra = TestClient(self.app, base_url="http://192.168.1.10", client=("192.168.1.20", 50000))
        self.addCleanup(otra.close)
        self.assertEqual(otra.get("/").status_code, 403)
        self.api.put("/api/red", headers=dueno, json={"activa": True})

        self.assertEqual(otra.get("/").status_code, 200)
        self.assertEqual(otra.get("/api/equipo").json(), {"local": False, "vinculado": False})
        for ruta in ("/api/usuarios", "/api/productos", "/docs", "/openapi.json"):
            self.assertEqual(otra.get(ruta).status_code, 403, ruta)

        codigo = self.api.post("/api/equipos/codigo", headers=dueno).json()["codigo"]
        malo = "000000" if codigo != "000000" else "111111"
        self.assertEqual(otra.post("/api/vincular", json={"codigo": malo}).status_code, 403)
        r = otra.post("/api/vincular", json={"codigo": codigo, "nombre": "Caja 2"})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertIn("httponly", r.headers["set-cookie"].lower())
        self.assertEqual(otra.post("/api/vincular", json={"codigo": codigo}).status_code, 403)

        self.assertEqual(len(otra.get("/api/usuarios").json()), 5)
        sesion = otra.post("/api/sesion", json={"usuario_id": 1, "pin": "1111"}).json()["token"]
        remoto = {"Authorization": "Bearer " + sesion}
        self.assertEqual(otra.get("/api/resumen", headers=remoto).status_code, 200)
        for ruta in ("/api/respaldo", "/api/equipos"):
            self.assertEqual(otra.get(ruta, headers=remoto).status_code, 403, ruta)

        # Restaurar un respaldo viejo no le regresa el acceso a una caja quitada.
        copia = self.api.post("/api/respaldo", headers=dueno).json()["copias"][0]["nombre"]
        caja = self.api.get("/api/equipos", headers=dueno).json()["equipos"][0]
        self.assertEqual(caja["nombre"], "Caja 2")
        self.api.delete(f"/api/equipos/{caja['id']}", headers=dueno)
        self.api.post("/api/respaldo/restaurar", headers=dueno,
                      json={"nombre": copia, "pin_dueno": "1111"})
        self.assertEqual(otra.get("/api/usuarios").status_code, 403)

    def test_rechaza_paginas_ajenas_y_pedidos_enormes(self):
        self.assertEqual(self.api.get("/api/usuarios", headers={"Host": "malo.example"}).status_code, 400)
        ajeno = {"Origin": "http://malo.example"}
        self.assertEqual(self.api.post("/api/espera/1/retomar", headers=ajeno).status_code, 403)
        propio = {"Origin": "http://127.0.0.1"}
        self.assertEqual(self.api.post("/api/espera/999/retomar", headers=propio).status_code, 404)
        self.assertEqual(self.api.post("/api/vincular", content=b"x" * 6_000_001).status_code, 413)
        pagina = self.api.get("/")
        self.assertIn("frame-ancestors 'none'", pagina.headers["content-security-policy"])

    def test_cada_bloqueo_seguido_dura_el_doble(self):
        malo = {"usuario_id": 2, "pin": "0000"}
        with mock.patch("app.seguridad.time.monotonic") as reloj:
            reloj.return_value = 1000.0
            for _ in range(5):
                self.api.post("/api/sesion", json=malo)
            reloj.return_value = 1061.0
            for _ in range(5):
                self.assertEqual(self.api.post("/api/sesion", json=malo).status_code, 401)
            reloj.return_value = 1061.0 + 61
            self.assertEqual(self.api.post("/api/sesion", json=malo).status_code, 429)
            reloj.return_value = 1061.0 + 121
            bueno = {"usuario_id": 2, "pin": "2222"}
            self.assertEqual(self.api.post("/api/sesion", json=bueno).status_code, 200)


if __name__ == "__main__":
    unittest.main()
