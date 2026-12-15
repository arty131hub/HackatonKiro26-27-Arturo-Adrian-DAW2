-- Esquema SQLite de la aplicación de donaciones (caso ficticio Unicef).
-- Importes en céntimos enteros (Req. 3.7); fechas en ISO 8601 (YYYY-MM-DD).
-- Es idempotente: puede ejecutarse varias veces (CREATE ... IF NOT EXISTS).
-- Los valores de forma_pago y periodicidad deben coincidir con
-- FORMAS_PAGO y PERIODICIDADES de app/config.py.

-- Ficha única de la entidad (Req. 1.1): el CHECK impide una segunda fila.
CREATE TABLE IF NOT EXISTS entidad (
    id                    INTEGER PRIMARY KEY CHECK (id = 1),
    denominacion          TEXT NOT NULL,
    nif                   TEXT NOT NULL,
    domicilio             TEXT NOT NULL,
    acogida_ley_49_2002   INTEGER NOT NULL DEFAULT 0 CHECK (acogida_ley_49_2002 IN (0, 1)),
    destino_donaciones    TEXT NOT NULL,
    mision                TEXT NOT NULL,
    contacto_email        TEXT NOT NULL,
    contacto_telefono     TEXT NOT NULL
);

-- Donantes: el NIF se guarda normalizado y es único (Req. 2.4).
CREATE TABLE IF NOT EXISTS donante (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre_razon_social   TEXT NOT NULL,
    nif                   TEXT NOT NULL UNIQUE,
    domicilio_fiscal      TEXT NOT NULL,
    fecha_alta            TEXT NOT NULL
);

-- Donaciones periódicas (Req. 8.1).
CREATE TABLE IF NOT EXISTS donacion_periodica (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    id_donante            INTEGER NOT NULL REFERENCES donante (id),
    importe_centimos      INTEGER NOT NULL CHECK (importe_centimos > 0),
    forma_pago            TEXT NOT NULL
        CHECK (forma_pago IN ('transferencia', 'tarjeta', 'domiciliacion', 'efectivo', 'bizum')),
    periodicidad          TEXT NOT NULL CHECK (periodicidad IN ('mensual', 'anual')),
    fecha_inicio          TEXT NOT NULL,
    fecha_fin             TEXT
);

-- Donaciones en dinero (Req. 3). UNIQUE(id_periodica, periodo) hace
-- idempotente la generación de periódicas (Req. 8.3); SQLite permite varias
-- filas con NULL, así que no afecta a las donaciones puntuales.
CREATE TABLE IF NOT EXISTS donacion (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    id_donante            INTEGER NOT NULL REFERENCES donante (id),
    fecha                 TEXT NOT NULL,
    importe_centimos      INTEGER NOT NULL CHECK (importe_centimos > 0),
    forma_pago            TEXT NOT NULL
        CHECK (forma_pago IN ('transferencia', 'tarjeta', 'domiciliacion', 'efectivo', 'bizum')),
    id_periodica          INTEGER REFERENCES donacion_periodica (id),
    periodo               TEXT,
    UNIQUE (id_periodica, periodo)
);

CREATE INDEX IF NOT EXISTS idx_donacion_donante_fecha ON donacion (id_donante, fecha);

-- Certificados inmutables con instantánea de los datos (Req. 4.8, 6.4).
-- UNIQUE(id_donacion): un solo certificado individual por donación.
CREATE TABLE IF NOT EXISTS certificado (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    numero                  TEXT NOT NULL UNIQUE,
    tipo                    TEXT NOT NULL CHECK (tipo IN ('individual', 'anual')),
    id_donante              INTEGER NOT NULL REFERENCES donante (id),
    id_donacion             INTEGER UNIQUE REFERENCES donacion (id),
    ejercicio               INTEGER NOT NULL,
    importe_total_centimos  INTEGER NOT NULL CHECK (importe_total_centimos > 0),
    fecha_emision           TEXT NOT NULL,
    snapshot_json           TEXT NOT NULL,
    token_descarga          TEXT NOT NULL UNIQUE,
    obsoleto                INTEGER NOT NULL DEFAULT 0 CHECK (obsoleto IN (0, 1))
);

-- Un solo certificado anual por donante y ejercicio (Req. 6.4). Es un índice
-- parcial porque un donante puede tener varios certificados individuales en
-- el mismo ejercicio.
CREATE UNIQUE INDEX IF NOT EXISTS idx_certificado_anual_unico
    ON certificado (id_donante, ejercicio)
    WHERE tipo = 'anual';

-- Consentimientos RGPD con la versión de política aceptada (Req. 13.6).
-- Decisión (tarea 2.5): todo formulario con datos personales exige la casilla
-- de consentimiento, también la ficha de la entidad, que no tiene donante
-- asociado. Por eso id_donante admite NULL y se añade la columna ``contexto``
-- (formulario que originó la aceptación). El CHECK mantiene la coherencia:
-- un consentimiento 'donante' siempre lleva donante y uno 'entidad' nunca.
-- Los valores de contexto deben coincidir con CONTEXTO_CONSENTIMIENTO_* de
-- app/config.py. Una base de datos creada con el esquema anterior debe
-- recrearse (la tabla nunca tuvo filas).
CREATE TABLE IF NOT EXISTS consentimiento (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    id_donante            INTEGER REFERENCES donante (id),
    contexto              TEXT NOT NULL DEFAULT 'donante'
        CHECK (contexto IN ('donante', 'entidad')),
    version_politica      TEXT NOT NULL,
    fecha_aceptacion      TEXT NOT NULL,
    texto_hash            TEXT NOT NULL,
    CHECK (
        (contexto = 'donante' AND id_donante IS NOT NULL)
        OR (contexto = 'entidad' AND id_donante IS NULL)
    )
);
