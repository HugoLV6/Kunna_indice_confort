-- Base relacional en UTC. Solo se ejecuta al crear el volumen MySQL por primera vez.
CREATE TABLE IF NOT EXISTS mediciones (
  fuente VARCHAR(32) NOT NULL,
  magnitud VARCHAR(45) NOT NULL,
  dispositivo VARCHAR(64) NOT NULL,
  instante_utc DATETIME NOT NULL,
  sigua VARCHAR(20) NOT NULL,
  valor FLOAT NOT NULL,
  prioridad INT NOT NULL,
  procedencia VARCHAR(20) NOT NULL,
  PRIMARY KEY (fuente,magnitud,dispositivo,instante_utc),
  INDEX ix_mediciones_fecha (instante_utc),
  INDEX ix_mediciones_magnitud_fecha (magnitud,instante_utc)
) CHARACTER SET utf8mb4;

CREATE TABLE IF NOT EXISTS datos_horarios (
  hora_utc DATETIME NOT NULL,
  sigua VARCHAR(20) NOT NULL,
  zona VARCHAR(75) NOT NULL,
  fecha VARCHAR(10) NOT NULL,
  hora INT NOT NULL,
  comfort_index FLOAT NULL,
  co2 FLOAT NULL,
  temperatura_interior FLOAT NULL,
  humedad_interior FLOAT NULL,
  temperatura_exterior FLOAT NULL,
  entradas_indice FLOAT NULL,
  salidas_indice FLOAT NULL,
  balance_entradas_salidas FLOAT NULL,
  wifi_conexiones_medias_por_ap FLOAT NULL,
  PRIMARY KEY (hora_utc,sigua),
  INDEX ix_horarios_fecha (fecha)
) CHARACTER SET utf8mb4;

CREATE TABLE IF NOT EXISTS estado_getter (
  fuente VARCHAR(32) PRIMARY KEY,
  hasta_utc DATETIME NOT NULL
) CHARACTER SET utf8mb4;

CREATE TABLE IF NOT EXISTS modelos (
  version VARCHAR(40) PRIMARY KEY,
  entrenado_utc DATETIME NOT NULL,
  nombre VARCHAR(80) NOT NULL,
  variables JSON NOT NULL,
  mae_cv FLOAT NULL,
  mae_test FLOAT NULL,
  filas INT NULL
) CHARACTER SET utf8mb4;

CREATE TABLE IF NOT EXISTS predicciones (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  instante_utc DATETIME NOT NULL,
  sigua VARCHAR(20) NOT NULL,
  entrada JSON NOT NULL,
  valor_estimado FLOAT NOT NULL,
  modelo VARCHAR(40) NOT NULL,
  INDEX ix_predicciones_fecha (instante_utc)
) CHARACTER SET utf8mb4;
