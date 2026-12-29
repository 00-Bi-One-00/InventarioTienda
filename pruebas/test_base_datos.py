import sqlite3
import unittest

from app import cargar_datos, db


class BaseDatosTest(unittest.TestCase):
    def setUp(self):
        self.con = db.conectar(":memory:")
        db.crear_esquema(self.con)
        with self.con:
            cargar_datos.cargar(self.con)

    def tearDown(self):
        self.con.close()

    def uno(self, sql, *args):
        return self.con.execute(sql, args).fetchone()[0]

    def turno(self):
        return self.con.execute(
            "INSERT INTO turnos (usuario_id, fondo_inicial) VALUES (2, 50000)").lastrowid

    def venta(self, turno, total, metodo, cliente=None):
        return self.con.execute(
            """INSERT INTO ventas (estado, turno_id, usuario_id, metodo, cliente_id, total)
               VALUES ('pagada', ?, 2, ?, ?, ?)""", (turno, metodo, cliente, total)).lastrowid

    def test_catalogo_y_estados(self):
        self.assertGreaterEqual(self.uno("SELECT COUNT(*) FROM productos"), 100)
        estado = "SELECT estado FROM v_inventario WHERE nombre = ?"
        self.assertEqual(self.uno(estado, "Leche entera 1 L"), "Agotado")
        self.assertEqual(self.uno(estado, "Azúcar 1 kg"), "Crítico")
        self.assertEqual(self.uno(estado, "Jitomate"), "Bajo")
        self.assertEqual(self.uno(estado, "Arroz 1 kg"), "Suficiente")

    def test_movimientos_cambian_la_existencia(self):
        antes = self.uno("SELECT existencia FROM productos WHERE id = 1")
        self.con.execute("""INSERT INTO movimientos_inventario (producto_id, tipo, cantidad)
                            VALUES (1, 'venta', -1250)""")
        self.assertEqual(self.uno("SELECT existencia FROM productos WHERE id = 1"), antes - 1250)
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("DELETE FROM movimientos_inventario")

    def test_ya_no_hay_limite_de_cinco_usuarios(self):
        self.con.execute("""CREATE TRIGGER usuarios_maximo_alta BEFORE INSERT ON usuarios
                            BEGIN SELECT RAISE(ABORT, 'límite anterior'); END""")
        db.actualizar_esquema(self.con)
        self.con.execute("""INSERT INTO usuarios (nombre, rol, pin_hash, pin_sal)
                            VALUES ('Sexto', 'vendedor', x'00', x'00')""")

    def test_solo_una_caja_abierta(self):
        self.turno()
        with self.assertRaises(sqlite3.IntegrityError):
            self.turno()

    def test_fiado_requiere_cliente(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.venta(self.turno(), 1000, "fiado")

    def test_corte_y_saldo(self):
        turno = self.turno()
        cliente = self.con.execute(
            "INSERT INTO clientes (nombre, limite) VALUES ('Lupe', 80000)").lastrowid
        self.venta(turno, 234000, "efectivo")
        self.venta(turno, 86000, "tarjeta")
        self.venta(turno, 41250, "fiado", cliente)
        self.con.execute("""INSERT INTO abonos (cliente_id, turno_id, metodo, monto)
                            VALUES (?, ?, 'efectivo', 15000)""", (cliente, turno))
        self.con.executemany(
            """INSERT INTO movimientos_efectivo (turno_id, usuario_id, tipo, monto, motivo)
               VALUES (?, 2, ?, ?, 'x')""", [(turno, "entrada", 20000), (turno, "salida", 30000)])
        c = self.con.execute("SELECT * FROM v_corte WHERE turno_id = ?", (turno,)).fetchone()
        debe = (c["fondo_inicial"] + c["ventas_efectivo"] + c["abonos_efectivo"]
                + c["entradas"] - c["salidas"] - c["devoluciones_efectivo"])
        self.assertEqual(debe, 289000)
        self.assertEqual(self.uno("SELECT saldo FROM v_saldo_clientes WHERE id = ?", cliente), 26250)


if __name__ == "__main__":
    unittest.main()
