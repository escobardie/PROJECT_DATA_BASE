-- ==========================================================
-- CARGA INICIAL DE CATÁLOGOS TELECOM (MySQL 8)
-- ==========================================================
-- Tablas: telecom_zonatelecom, telecom_npatelecom,
--         telecom_conceptotelecom, telecom_recargotelecom
--
-- Coherente con los modelos de apps/telecom:
--   * codigo  -> lo genera CodeModel como PREFIJO-<id 6 dígitos>
--                ZONT (zona), CTEL (concepto), RTEL (recargo).
--                Aquí se inserta un código temporal y luego se
--                recalcula a partir del id, igual que hace Django.
--   * moneda  -> MonedaChoices: 'ARS' (mano de obra) / 'USD' (material).
--   * Re-ejecutable: ON DUPLICATE KEY UPDATE sobre las claves
--     únicas naturales (provincia / tipo+nombre / tipo), así que
--     no duplica filas y actualiza precios y factores.
-- ==========================================================

USE cuenta_cliente_star6;

SET NAMES utf8mb4;

START TRANSACTION;

-- ==========================================================
-- 1. ZONAS (clave única: provincia)
-- ==========================================================
-- 'AMBA y Capital' cubre CABA y Buenos Aires (PROVINCIAS_POR_ZONA),
-- pero 'Buenos Aires' tiene su propia fila y tiene prioridad.

INSERT INTO telecom_zonatelecom
    (codigo, created_at, updated_at, is_active,
     region, provincia, ciudad_cabecera, factor_multiplicador)
SELECT
    CONCAT('TMP-', LEFT(MD5(z.provincia), 16)),
    NOW(), NOW(), 1,
    z.region, z.provincia, z.ciudad_cabecera, z.factor
FROM (
              SELECT 'Capital Federal y AMBA' AS region, 'AMBA y Capital' AS provincia, 'CABA' AS ciudad_cabecera, 1.00 AS factor
    UNION ALL SELECT 'Capital Federal y AMBA',        'Buenos Aires',        'CABA',                                1.50
    UNION ALL SELECT 'Pcia Buenos Aires, Centro-SUR', 'La Pampa',            'Santa Rosa',                          1.80
    UNION ALL SELECT 'Pcia Buenos Aires, Centro-SUR', 'Neuquén',             'Neuquén',                             1.80
    UNION ALL SELECT 'Pcia Buenos Aires, Centro-SUR', 'Río Negro',           'Viedma',                              1.80
    UNION ALL SELECT 'NOA',                           'Santiago del Estero', 'Santiago del Estero',                 1.30
    UNION ALL SELECT 'NOA',                           'Catamarca',           'San Fernando del Valle de Catamarca', 1.30
    UNION ALL SELECT 'NOA',                           'Salta',               'Salta',                               1.30
    UNION ALL SELECT 'NOA',                           'Jujuy',               'San Salvador de Jujuy',               1.30
    UNION ALL SELECT 'NOA',                           'Tucumán',             'San Miguel de Tucumán',               1.30
    UNION ALL SELECT 'SUR',                           'Chubut',              'Rawson',                              2.00
    UNION ALL SELECT 'SUR',                           'Santa Cruz',          'Río Gallegos',                        2.00
    UNION ALL SELECT 'SUR',                           'Tierra del Fuego',    'Ushuaia',                             2.00
    UNION ALL SELECT 'Mediterránea y CUYO',           'Córdoba',             'Córdoba',                             1.30
    UNION ALL SELECT 'Mediterránea y CUYO',           'La Rioja',            'La Rioja',                            1.30
    UNION ALL SELECT 'Mediterránea y CUYO',           'Mendoza',             'Mendoza',                             1.30
    UNION ALL SELECT 'Mediterránea y CUYO',           'San Luis',            'San Luis',                            1.30
    UNION ALL SELECT 'Mediterránea y CUYO',           'San Juan',            'San Juan',                            1.30
    UNION ALL SELECT 'Litoral',                       'Santa Fe',            'Santa Fe',                            1.20
    UNION ALL SELECT 'Litoral',                       'Entre Ríos',          'Paraná',                              1.20
    UNION ALL SELECT 'Litoral',                       'Chaco',               'Resistencia',                         1.20
    UNION ALL SELECT 'Litoral',                       'Formosa',             'Formosa',                             1.20
    UNION ALL SELECT 'Litoral',                       'Misiones',            'Posadas',                             1.20
    UNION ALL SELECT 'Litoral',                       'Corrientes',          'Corrientes',                          1.20
) AS z
ON DUPLICATE KEY UPDATE
    region               = VALUES(region),
    ciudad_cabecera      = VALUES(ciudad_cabecera),
    factor_multiplicador = VALUES(factor_multiplicador),
    is_active            = 1,
    updated_at           = NOW();

-- Código definitivo = ZONT-<id>, como CodeModel.save()
UPDATE telecom_zonatelecom
SET codigo = CONCAT('ZONT-', LPAD(id, 6, '0'))
WHERE id > 0
  AND codigo <> CONCAT('ZONT-', LPAD(id, 6, '0'));


-- ==========================================================
-- 2. NPA VIGENTES (clave única: numero)
-- ==========================================================
-- Listas de precios que entrega Telecom. Una por tipo.

INSERT INTO telecom_npatelecom
    (created_at, updated_at, is_active, numero, tipo, descripcion, vigente)
VALUES
    (NOW(), NOW(), 1, '7600035323', 'MANO_DE_OBRA', 'Mano de obra', 1),
    (NOW(), NOW(), 1, '7600035344', 'MATERIAL', 'Materiales - obras menores', 1)
ON DUPLICATE KEY UPDATE
    tipo       = VALUES(tipo),
    vigente    = 1,
    is_active  = 1,
    updated_at = NOW();

-- Solo una NPA vigente por tipo.
UPDATE telecom_npatelecom
SET vigente = 0
WHERE numero NOT IN ('7600035323', '7600035344');


-- ==========================================================
-- 3. ÍTEMS DE NPA (clave única: npa + nombre)
-- ==========================================================
-- Cada ítem va a la NPA vigente de su tipo.
-- La moneda se deriva del tipo (ConceptoTelecom.MONEDA_POR_TIPO):
--   MANO_DE_OBRA -> ARS   |   MATERIAL -> USD

INSERT INTO telecom_conceptotelecom
    (codigo, created_at, updated_at, is_active,
     npa_id, codigo_npa, tipo, nombre, descripcion, moneda, precio_unitario)
SELECT
    CONCAT('TMP-', LEFT(MD5(CONCAT(c.tipo, '|', c.nombre)), 16)),
    NOW(), NOW(), 1,
    n.npa_id, '', c.tipo, c.nombre, c.descripcion,
    CASE c.tipo WHEN 'MATERIAL' THEN 'USD' ELSE 'ARS' END,
    c.precio
FROM (
    -- -------------------- MANO DE OBRA (ARS) --------------------
              SELECT 'MANO_DE_OBRA' AS tipo, 'Reemplazo Panel de alarma' AS nombre, 'Incluye: gabinete, teclado, fuente, comunicador IP y batería' AS descripcion, 145000.00 AS precio
    UNION ALL SELECT 'MANO_DE_OBRA', 'Placa de Panel de alarma', 'Incluye: fijación, configuración en sitio y en sistema de gestión, puesta a punto, conexionado, energía, etc', 67425.00
    UNION ALL SELECT 'MANO_DE_OBRA', 'Gabinete adicional', 'Incluye: Fuentes, transformadores, placas expansoras, térmicas, fusibles, baterías, comunicador IP', 54375.00
    UNION ALL SELECT 'MANO_DE_OBRA', 'Instalación de dispositivo de Intrusión', 'Tipo: Magnetico; PIR; Placa expansora; Fuente de alimentación; Sensor Sísmico; Barrera Infraroja; Teclado; Pulsador Fijo e Inalámbrico; Sirena; Backup Celular; Comunicador IP; Módulo de Relé; Receptor Inalámbrico; Magnetico Inalámbrico; PIR Inalámbrico. (Incluye: fijación, configuración en sitio y en sistemas de gestión, puesta a punto, conexionado, accesorios, energía, etc.)', 31537.50
    UNION ALL SELECT 'MANO_DE_OBRA', 'Gabinete exterior interior', 'Incluye: fijación, configuración en sitio y en sistemas de gestión, puesta a punto, conexionado, energía, etc', 36250.00
    UNION ALL SELECT 'MANO_DE_OBRA', 'Software DVR / NVR', '', 45312.00
    UNION ALL SELECT 'MANO_DE_OBRA', 'Instalación Dispositivo de CCTV', 'Tipo: DVR /NVR / DVR; Cámara CCTV; Domo PTZ; Gabinete Exterior Cámara; Convertidor de Cu a FO y de FO a Cu; Cámara IP; Switch POE Fortinet (incluye: completo, fijación, configuración, puesta a punto, conexionado, energía, actualización firmware, etc)', 32978.50
    UNION ALL SELECT 'MANO_DE_OBRA', 'Rack', 'Incluye: bandejas, PDU, coolers', 36250.00
    UNION ALL SELECT 'MANO_DE_OBRA', 'Instalación Eléctrica de CCTV', 'Tipo: PDB; Ballonera; UPS; Patchera; Inyector POE; Fuente para riel; Fuente', 36250.00
    UNION ALL SELECT 'MANO_DE_OBRA', 'Patch FO de 50 y 100 mts', 'Incluye: fijación, configuración, conexionado, energía, etc', 54375.00
    UNION ALL SELECT 'MANO_DE_OBRA', 'Instalación Dispositivo CDA', 'Tipo: Tableros; Golpe de Puño; Retención Electromagnética 600lb y 1200lb; Contactor Tetrapolar; Pulsador REX; Switch; Fuentes; Lectores Proximidad; Disyuntor (incluye: fijación, configuración, puesta a punto, conexionado, red, etc)', 36250.00
    UNION ALL SELECT 'MANO_DE_OBRA', 'Instalación Molinete', 'Tipo: Molinete con Buzón; Sin Buzón; Ciego; Puerta discapacitado; Barrera Vehicular (incluye: fijación, configuración en sitio y en sistemas de gestión, puesta a punto, conexionado, energía, red, etc)', 145000.00
    UNION ALL SELECT 'MANO_DE_OBRA', 'Instalación Dispositivo CDA 2', 'Tipo: Cerradura Automática Electrónica; Electro Pestillo; Biométrico; Tablet; Cerradura Motorizada (incluye: fijación, configuración en sitio y en sistemas de gestión, puesta a punto, conexionado, energía, red, etc)', 54375.00
    UNION ALL SELECT 'MANO_DE_OBRA', 'Tablero Eléctrico', 'Incluye: fijación, configuración, puesta a punto, conexionado, energía, etc', 27185.50
    UNION ALL SELECT 'MANO_DE_OBRA', 'Enclosure', 'Incluye: fijación, configuración, puesta a punto, conexionado, energía, etc', 27185.50
    UNION ALL SELECT 'MANO_DE_OBRA', 'Controlador de Edificio IC', 'Incluye: fijación, configuración, puesta a punto, conexionado, energía, en sistemas de gestión, etc', 36250.00
    UNION ALL SELECT 'MANO_DE_OBRA', 'Controladora de puerta R2', 'Incluye: fijación, configuración, puesta a punto, conexionado, energía, etc', 27185.50
    UNION ALL SELECT 'MANO_DE_OBRA', 'Prot. Antivandálica Lector de tarjetas de proximidad', '', 18125.00
    UNION ALL SELECT 'MANO_DE_OBRA', 'Ranura seguridad extraíble', 'Incluye fijación, etc', 27185.50
    UNION ALL SELECT 'MANO_DE_OBRA', 'Inverter 48VCC 220 VAC', 'Incluye: fijación, configuración, puesta a punto, conexionado, energía, etc', 54375.00
    UNION ALL SELECT 'MANO_DE_OBRA', 'Valor fijo x relevamiento', 'Sólo a partir de 50 km', 283394.84
    UNION ALL SELECT 'MANO_DE_OBRA', 'Valor por cada km entre cabecera y sitio de obra', 'Suma ida y vuelta. Sólo a partir de 50 km', 255.84
    UNION ALL SELECT 'MANO_DE_OBRA', 'Traslado de materiales por cada km entre cabecera y obra', 'Suma ida y vuelta', 166.30
    UNION ALL SELECT 'MANO_DE_OBRA', 'Medios de elevación', '', 745000.00
    UNION ALL SELECT 'MANO_DE_OBRA', 'Zanjeado y soterrado de caño 1", 1,5" y 2"', 'Caño flexible sobre entre arena y ladrillo superior', 80000.00
    UNION ALL SELECT 'MANO_DE_OBRA', 'Instalación de ménsulas', 'Ej.: para UPS 1º 2kva', 9000.00

    -- -------------------- MATERIALES (USD) ----------------------
    UNION ALL SELECT 'MATERIAL', 'Cable UTP cat 6 ext.', 'Incl. acces incluyen terminales, capuchones, RJ45', 3.91
    UNION ALL SELECT 'MATERIAL', 'Cable Unipolar 1,5 mm', 'Incluyen terminales', 1.42
    UNION ALL SELECT 'MATERIAL', 'Cable RG59', 'Incluye fichas BNC', 2.69
    UNION ALL SELECT 'MATERIAL', 'Cable Unipolar 2,5 mm', 'Incluyen terminales', 2.12
    UNION ALL SELECT 'MATERIAL', 'Cable Unipolar 4 mm', 'Incluye terminales', 3.25
    UNION ALL SELECT 'MATERIAL', 'Cable Unipolar 10 mm', 'Incluye terminales', 3.77
    UNION ALL SELECT 'MATERIAL', 'Cable Unipolar 16 mm', 'Incluye terminales', 5.49
    UNION ALL SELECT 'MATERIAL', 'Cable t/taller 3 hilos c/acc 3 x 2,5 mm', 'Incluye terminales', 7.20
    UNION ALL SELECT 'MATERIAL', 'Cable sintenax 3 x 2,5 mm', 'Incluye terminales', 7.33
    UNION ALL SELECT 'MATERIAL', 'Cable multipar 4 pares', 'Incluyen terminales', 1.82
    UNION ALL SELECT 'MATERIAL', 'Cable Belden 9537', 'Incl. acces.', 1.60
    UNION ALL SELECT 'MATERIAL', 'Cable Belden 9538', 'Incl. acces.', 2.93
    UNION ALL SELECT 'MATERIAL', 'Cable Belden 9842', 'Incl. acces.', 3.90
    UNION ALL SELECT 'MATERIAL', 'Interruptor termomagnético hasta 32 amp (2 Polos)', '', 35.46
    UNION ALL SELECT 'MATERIAL', 'Pase de losa 15 x 15', '', 15.03
    UNION ALL SELECT 'MATERIAL', 'Suministro e instalación exterior de caño galvanizado marca Daysa Sección Ø 3/4"', 'En trazado vertical y horizontal, incluido provisión de elementos de fijación (grampas Olmar y rieles) y accesorios (conectores, cajas y cuplas), totalmente instalado, conectado y funcionando.', 31.47
    UNION ALL SELECT 'MATERIAL', 'Suministro e instalación exterior de caño galvanizado marca Daysa Sección Ø 1"', 'En trazado vertical y horizontal, incluido provisión de elementos de fijación (grampas Olmar y rieles) y accesorios (conectores, cajas y cuplas), totalmente instalado, conectado y funcionando.', 34.00
    UNION ALL SELECT 'MATERIAL', 'Suministro e instalación exterior de caño galvanizado marca Daysa Sección Ø 2"', 'En trazado vertical y horizontal, incluido provisión de elementos de fijación (grampas Olmar y rieles) y accesorios (conectores, cajas y cuplas), totalmente instalado, conectado y funcionando.', 103.19
    UNION ALL SELECT 'MATERIAL', 'Suministro e instalación de caño flexible metálico envainado en PVC Sección Ø 3/4"', 'En trazado vertical y horizontal, incluido provisión de elementos de fijación (grampas Olmar y rieles) y accesorios (conectores, cajas), totalmente instalado, conectado y funcionando.', 24.94
    UNION ALL SELECT 'MATERIAL', 'Suministro e instalación de caño flexible metálico envainado en PVC Sección Ø 1"', 'En trazado vertical y horizontal, incluido provisión de elementos de fijación (grampas Olmar y rieles) y accesorios (conectores, cajas), totalmente instalado, conectado y funcionando.', 28.58
    UNION ALL SELECT 'MATERIAL', 'Suministro e instalación de caño flexible metálico envainado en PVC Sección Ø 2"', 'En trazado vertical y horizontal, incluido provisión de elementos de fijación (grampas Olmar y rieles) y accesorios (conectores, cajas), totalmente instalado, conectado y funcionando.', 33.71
    UNION ALL SELECT 'MATERIAL', 'Suministro e instalación de bandeja portacable 50 mm a 100 mm (con tapa)', 'Con protección anticorrosiva de zincado electrolítico en trazado horizontal y vertical, incluido elementos de sujeción, accesorios (uniones y curvas) y herrería, tipo chapa perforada o escalera.', 30.00
    UNION ALL SELECT 'MATERIAL', 'Suministro e instalación de bandeja portacable 150 mm a 200 mm (con tapa)', 'Con protección anticorrosiva de zincado electrolítico en trazado horizontal y vertical, incluido elementos de sujeción, accesorios (uniones y curvas) y herrería, tipo chapa perforada o escalera.', 37.00
    UNION ALL SELECT 'MATERIAL', 'Suministro e instalación de zócaloducto de PVC hasta 100 x 50 mm Tipo Zoloda', 'En trazado vertical y horizontal, incluido elementos de sujeción, accesorios y tapa, totalmente instalado, conectado y funcionando.', 22.50
) AS c
JOIN (
    SELECT id AS npa_id, tipo AS npa_tipo
    FROM telecom_npatelecom
    WHERE vigente = 1
) AS n ON n.npa_tipo = c.tipo
ON DUPLICATE KEY UPDATE
    descripcion     = VALUES(descripcion),
    moneda          = VALUES(moneda),
    precio_unitario = VALUES(precio_unitario),
    is_active       = 1,
    updated_at      = NOW();

-- Código definitivo = CTEL-<id>
UPDATE telecom_conceptotelecom
SET codigo = CONCAT('CTEL-', LPAD(id, 6, '0'))
WHERE id > 0
  AND codigo <> CONCAT('CTEL-', LPAD(id, 6, '0'));


-- ==========================================================
-- 4. RECARGOS (clave única: tipo)
-- ==========================================================
-- Valores de TipoRecargoTelecomChoices. Los combos no listados
-- (p. ej. instalación diurna) no llevan recargo.

INSERT INTO telecom_recargotelecom
    (codigo, created_at, updated_at, is_active, tipo, factor)
SELECT
    CONCAT('TMP-', LEFT(MD5(r.tipo), 16)),
    NOW(), NOW(), 1,
    r.tipo, r.factor
FROM (
              SELECT 'INSTALACION_NOCTURNO_0_50' AS tipo, 1.20 AS factor
    UNION ALL SELECT 'INSTALACION_NOCTURNO_50_MAS',      1.25
    UNION ALL SELECT 'DESINSTALACION_DIURNO_50_MAS',     1.25
    UNION ALL SELECT 'DESINSTALACION_NOCTURNO_0_50',     1.25
    UNION ALL SELECT 'REINSTALACION_NOCTURNO_0_50',      1.25
    UNION ALL SELECT 'REINSTALACION_NOCTURNO_50_MAS',    1.25
    UNION ALL SELECT 'SABADO',                           1.20
    UNION ALL SELECT 'DOMINGO',                          1.35
    UNION ALL SELECT 'FERIADO',                          1.35
) AS r
ON DUPLICATE KEY UPDATE
    factor     = VALUES(factor),
    is_active  = 1,
    updated_at = NOW();

-- Código definitivo = RTEL-<id>
UPDATE telecom_recargotelecom
SET codigo = CONCAT('RTEL-', LPAD(id, 6, '0'))
WHERE id > 0
  AND codigo <> CONCAT('RTEL-', LPAD(id, 6, '0'));

COMMIT;


-- ==========================================================
-- 5. VERIFICACIÓN
-- ==========================================================
-- Esperado: 24 zonas, 2 NPA, 26 ítems ARS + 24 USD, 9 recargos.

SELECT 'zonas' AS tabla, COUNT(*) AS filas FROM telecom_zonatelecom
UNION ALL
SELECT 'npa', COUNT(*) FROM telecom_npatelecom
UNION ALL
SELECT CONCAT('conceptos ', tipo, ' ', moneda), COUNT(*)
FROM telecom_conceptotelecom GROUP BY tipo, moneda
UNION ALL
SELECT 'recargos', COUNT(*) FROM telecom_recargotelecom;

-- Debe devolver 0 filas (moneda incoherente con el tipo)
SELECT codigo, tipo, moneda
FROM telecom_conceptotelecom
WHERE (tipo = 'MANO_DE_OBRA' AND moneda <> 'ARS')
   OR (tipo = 'MATERIAL'     AND moneda <> 'USD');
