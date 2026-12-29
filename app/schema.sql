-- Base de datos del sistema de inventario (SQLite).
-- Unidades usadas en todo el esquema, para evitar errores de redondeo:
--   dinero   : centavos (INTEGER). $28.50 = 2850
--   cantidad : milésimas (INTEGER). 1 pieza = 1000; 1.250 kg = 1250
--   fechas   : texto ISO en hora local, 'AAAA-MM-DD HH:MM:SS'

CREATE TABLE usuarios (
    id        INTEGER PRIMARY KEY,
    nombre    TEXT NOT NULL UNIQUE,
    rol       TEXT NOT NULL CHECK (rol IN ('dueno', 'vendedor')),
    pin_hash  BLOB NOT NULL,
    pin_sal   BLOB NOT NULL,
    activo    INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1))
);

CREATE TRIGGER usuarios_maximo_alta BEFORE INSERT ON usuarios
WHEN NEW.activo = 1 AND (SELECT COUNT(*) FROM usuarios WHERE activo = 1) >= 5
BEGIN SELECT RAISE(ABORT, 'Solo se permiten 5 usuarios activos'); END;

CREATE TRIGGER usuarios_maximo_cambio BEFORE UPDATE OF activo ON usuarios
WHEN NEW.activo = 1 AND OLD.activo = 0 AND (SELECT COUNT(*) FROM usuarios WHERE activo = 1) >= 5
BEGIN SELECT RAISE(ABORT, 'Solo se permiten 5 usuarios activos'); END;

CREATE TABLE categorias (
    id      INTEGER PRIMARY KEY,
    nombre  TEXT NOT NULL UNIQUE
);

CREATE TABLE productos (
    id                INTEGER PRIMARY KEY,
    nombre            TEXT NOT NULL UNIQUE,
    categoria_id      INTEGER NOT NULL REFERENCES categorias(id),
    codigo_barras     TEXT UNIQUE,
    codigo_corto      TEXT UNIQUE,
    unidad            TEXT NOT NULL CHECK (unidad IN ('pieza', 'kg')),
    precio            INTEGER NOT NULL CHECK (precio >= 0),
    costo             INTEGER NOT NULL DEFAULT 0 CHECK (costo >= 0),
    minimo            INTEGER NOT NULL DEFAULT 0 CHECK (minimo >= 0),
    -- Se actualiza sola con movimientos_inventario. Puede quedar negativa:
    -- no se bloquea una venta porque el conteo esté desfasado.
    existencia        INTEGER NOT NULL DEFAULT 0,
    precio_cambiante  INTEGER NOT NULL DEFAULT 0 CHECK (precio_cambiante IN (0, 1)),
    activo            INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1))
);

CREATE TABLE presentaciones (
    id           INTEGER PRIMARY KEY,
    producto_id  INTEGER NOT NULL REFERENCES productos(id),
    nombre       TEXT NOT NULL,
    cantidad     INTEGER NOT NULL CHECK (cantidad > 0),
    costo        INTEGER NOT NULL CHECK (costo >= 0),
    UNIQUE (producto_id, nombre)
);

CREATE TABLE precios_mayoreo (
    producto_id  INTEGER NOT NULL REFERENCES productos(id),
    desde        INTEGER NOT NULL CHECK (desde > 0),
    precio       INTEGER NOT NULL CHECK (precio >= 0),
    PRIMARY KEY (producto_id, desde)
);

CREATE TABLE historial_precios (
    id           INTEGER PRIMARY KEY,
    producto_id  INTEGER NOT NULL REFERENCES productos(id),
    anterior     INTEGER NOT NULL,
    nuevo        INTEGER NOT NULL,
    usuario_id   INTEGER REFERENCES usuarios(id),
    fecha        TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE movimientos_inventario (
    id           INTEGER PRIMARY KEY,
    producto_id  INTEGER NOT NULL REFERENCES productos(id),
    tipo         TEXT NOT NULL CHECK (tipo IN
                 ('inicial', 'entrada', 'venta', 'devolucion', 'cancelacion', 'merma', 'ajuste')),
    cantidad     INTEGER NOT NULL,  -- positiva suma, negativa resta
    referencia   INTEGER,           -- id de la venta, entrada o devolución
    usuario_id   INTEGER REFERENCES usuarios(id),
    fecha        TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TRIGGER movimientos_suman AFTER INSERT ON movimientos_inventario
BEGIN
    UPDATE productos SET existencia = existencia + NEW.cantidad WHERE id = NEW.producto_id;
END;

CREATE TRIGGER movimientos_no_se_editan BEFORE UPDATE ON movimientos_inventario
BEGIN SELECT RAISE(ABORT, 'Los movimientos no se editan; registra un ajuste'); END;

CREATE TRIGGER movimientos_no_se_borran BEFORE DELETE ON movimientos_inventario
BEGIN SELECT RAISE(ABORT, 'Los movimientos no se borran; registra un ajuste'); END;

CREATE TABLE entradas (
    id          INTEGER PRIMARY KEY,
    proveedor   TEXT,
    estado      TEXT NOT NULL DEFAULT 'borrador' CHECK (estado IN ('borrador', 'guardada')),
    usuario_id  INTEGER REFERENCES usuarios(id),
    fecha       TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE entrada_lineas (
    id           INTEGER PRIMARY KEY,
    entrada_id   INTEGER NOT NULL REFERENCES entradas(id),
    producto_id  INTEGER NOT NULL REFERENCES productos(id),
    cantidad     INTEGER NOT NULL CHECK (cantidad > 0),
    costo_total  INTEGER NOT NULL CHECK (costo_total >= 0)
);

CREATE TABLE turnos (
    id             INTEGER PRIMARY KEY,
    usuario_id     INTEGER NOT NULL REFERENCES usuarios(id),
    abierto_en     TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    fondo_inicial  INTEGER NOT NULL CHECK (fondo_inicial >= 0),
    cerrado_en     TEXT,
    contado        INTEGER,
    esperado       INTEGER,
    nota           TEXT
);

-- Solo una caja abierta a la vez.
CREATE UNIQUE INDEX turno_unico_abierto ON turnos ((1)) WHERE cerrado_en IS NULL;

CREATE TABLE clientes (
    id      INTEGER PRIMARY KEY,
    nombre  TEXT NOT NULL UNIQUE,
    limite  INTEGER NOT NULL DEFAULT 0 CHECK (limite >= 0),
    activo  INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1)),
    creado_por  INTEGER REFERENCES usuarios(id),
    creado_en   TEXT
);

CREATE TABLE ventas (
    id          INTEGER PRIMARY KEY,
    estado      TEXT NOT NULL CHECK (estado IN ('espera', 'pagada', 'cancelada')),
    etiqueta    TEXT,                             -- nombre del ticket en espera
    turno_id    INTEGER REFERENCES turnos(id),
    usuario_id  INTEGER REFERENCES usuarios(id),  -- vacío = venta rápida sin PIN
    metodo      TEXT CHECK (metodo IN ('efectivo', 'tarjeta', 'fiado')),
    cliente_id  INTEGER REFERENCES clientes(id),
    total       INTEGER NOT NULL DEFAULT 0 CHECK (total >= 0),
    recibido    INTEGER,
    fecha       TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    CHECK (estado = 'espera' OR (turno_id IS NOT NULL AND metodo IS NOT NULL)),
    CHECK (metodo IS NOT 'fiado' OR cliente_id IS NOT NULL)
);

CREATE TABLE venta_lineas (
    id               INTEGER PRIMARY KEY,
    venta_id         INTEGER NOT NULL REFERENCES ventas(id),
    producto_id      INTEGER NOT NULL REFERENCES productos(id),
    cantidad         INTEGER NOT NULL CHECK (cantidad > 0),
    precio_unitario  INTEGER NOT NULL CHECK (precio_unitario >= 0),
    precio_normal    INTEGER NOT NULL CHECK (precio_normal >= 0),
    tipo_precio      TEXT NOT NULL DEFAULT 'normal'
                     CHECK (tipo_precio IN ('normal', 'mayoreo', 'especial')),
    importe          INTEGER NOT NULL CHECK (importe >= 0)
);

CREATE TABLE abonos (
    id          INTEGER PRIMARY KEY,
    cliente_id  INTEGER NOT NULL REFERENCES clientes(id),
    turno_id    INTEGER NOT NULL REFERENCES turnos(id),
    usuario_id  INTEGER REFERENCES usuarios(id),
    metodo      TEXT NOT NULL CHECK (metodo IN ('efectivo', 'tarjeta')),
    monto       INTEGER NOT NULL CHECK (monto > 0),
    fecha       TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE movimientos_efectivo (
    id          INTEGER PRIMARY KEY,
    turno_id    INTEGER NOT NULL REFERENCES turnos(id),
    usuario_id  INTEGER NOT NULL REFERENCES usuarios(id),
    tipo        TEXT NOT NULL CHECK (tipo IN ('entrada', 'salida')),
    monto       INTEGER NOT NULL CHECK (monto > 0),
    motivo      TEXT NOT NULL,
    nota        TEXT,
    fecha       TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE devoluciones (
    id          INTEGER PRIMARY KEY,
    venta_id    INTEGER NOT NULL REFERENCES ventas(id),
    turno_id    INTEGER NOT NULL REFERENCES turnos(id),
    usuario_id  INTEGER NOT NULL REFERENCES usuarios(id),
    metodo      TEXT NOT NULL CHECK (metodo IN ('efectivo', 'tarjeta', 'fiado')),
    motivo      TEXT NOT NULL,
    total       INTEGER NOT NULL CHECK (total >= 0),
    fecha       TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE devolucion_lineas (
    id              INTEGER PRIMARY KEY,
    devolucion_id   INTEGER NOT NULL REFERENCES devoluciones(id),
    venta_linea_id  INTEGER NOT NULL REFERENCES venta_lineas(id),
    cantidad        INTEGER NOT NULL CHECK (cantidad > 0),
    destino         TEXT NOT NULL CHECK (destino IN ('anaquel', 'merma')),
    importe         INTEGER NOT NULL CHECK (importe >= 0)
);

CREATE TABLE configuracion (
    clave  TEXT PRIMARY KEY,
    valor  TEXT NOT NULL
);

CREATE TABLE notas (
    id         INTEGER PRIMARY KEY,
    texto      TEXT NOT NULL,
    creado_por INTEGER NOT NULL REFERENCES usuarios(id),
    creado_en  TEXT NOT NULL,
    hecha_en   TEXT
);

CREATE INDEX idx_movimientos_producto ON movimientos_inventario (producto_id, fecha);
CREATE INDEX idx_ventas_fecha ON ventas (fecha);
CREATE INDEX idx_ventas_turno ON ventas (turno_id);
CREATE INDEX idx_lineas_venta ON venta_lineas (venta_id);

-- Estado del inventario: la misma regla del prototipo.
CREATE VIEW v_inventario AS
SELECT p.id, p.nombre, c.nombre AS categoria, p.unidad, p.precio, p.existencia, p.minimo,
       CASE
           WHEN p.existencia <= 0 THEN 'Agotado'
           WHEN p.existencia * 2 <= p.minimo THEN 'Crítico'
           WHEN p.existencia < p.minimo THEN 'Bajo'
           ELSE 'Suficiente'
       END AS estado
FROM productos p JOIN categorias c ON c.id = p.categoria_id
WHERE p.activo = 1;

-- Lo que debe cada cliente. Una venta cancelada deja de contar.
CREATE VIEW v_saldo_clientes AS
SELECT c.id, c.nombre, c.limite,
       COALESCE((SELECT SUM(total) FROM ventas
                 WHERE cliente_id = c.id AND metodo = 'fiado' AND estado = 'pagada'), 0)
     - COALESCE((SELECT SUM(monto) FROM abonos WHERE cliente_id = c.id), 0)
     - COALESCE((SELECT SUM(d.total) FROM devoluciones d JOIN ventas v ON v.id = d.venta_id
                 WHERE v.cliente_id = c.id AND d.metodo = 'fiado' AND v.estado = 'pagada'), 0) AS saldo
FROM clientes c;

-- Efectivo que debe haber en caja por turno (corte de caja).
CREATE VIEW v_corte AS
SELECT t.id AS turno_id, t.fondo_inicial,
       COALESCE((SELECT SUM(total) FROM ventas
                 WHERE turno_id = t.id AND metodo = 'efectivo' AND estado = 'pagada'), 0) AS ventas_efectivo,
       COALESCE((SELECT SUM(monto) FROM abonos
                 WHERE turno_id = t.id AND metodo = 'efectivo'), 0) AS abonos_efectivo,
       COALESCE((SELECT SUM(monto) FROM movimientos_efectivo
                 WHERE turno_id = t.id AND tipo = 'entrada'), 0) AS entradas,
       COALESCE((SELECT SUM(monto) FROM movimientos_efectivo
                 WHERE turno_id = t.id AND tipo = 'salida'), 0) AS salidas,
       COALESCE((SELECT SUM(total) FROM devoluciones
                 WHERE turno_id = t.id AND metodo = 'efectivo'), 0) AS devoluciones_efectivo
FROM turnos t;
