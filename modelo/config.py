"""Configuracion pequena y compartida por los tres servicios con lógica Python."""
import json
import os
from pathlib import Path

SENSORS = json.loads(Path(__file__).with_name('sensores.json').read_text(encoding='utf-8'))
ROOMS = {
    '0033PB005': 'Mediateca',
    '0033PB134': 'Sala 0',
    '0033PB083': 'Sala 24h',
    '0033PB039': 'Politécnica',
    '0033P1001': 'Filosofía y Letras P1',
    '0033P2001': 'Filosofía y Letras P2',
}
FILES = {
    'biblioteca index.csv': ('biblioteca_interior', 'comfort_index'),
    'biblioteca co2.csv': ('biblioteca_interior', 'CO2'),
    'biblioteca temperatura.csv': ('biblioteca_interior', 'Temperatura'),
    'biblioteca humedead.csv': ('biblioteca_interior', 'Humedad'),
    'conteo_in.csv': ('conteo_biblioteca', 'in'),
    'conteo_out.csv': ('conteo_biblioteca', 'out'),
    'conteo_capacity.csv': ('conteo_biblioteca', 'capacity'),
    'datos wifi.csv': ('wifi', 'connections'),
    'temperaturas.csv': ('clima', 'temp_c'),
}
API = {
    'biblioteca_interior': {'token': 'KUNNA_TOKEN_BIBLIOTECA_INTERIOR', 'interval': 15,
          'ids': list(SENSORS['biblioteca_interior']),
          'magnitudes': ['comfort_index', 'CO2', 'Temperatura', 'Humedad']},
    'conteo_biblioteca': {'token': 'KUNNA_TOKEN_CONTEO_BIBLIOTECA', 'interval': 15,
          'ids': list(SENSORS['conteo_biblioteca']), 'magnitudes': ['in','out','capacity']},
    'wifi': {'token': 'KUNNA_TOKEN_WIFI', 'interval': 15,
          'ids': list(SENSORS['wifi']), 'magnitudes': ['connections']},
    'clima': {'token': 'KUNNA_TOKEN_CLIMA', 'interval': 60,
          'ids': ['jardinua'], 'magnitudes': ['temp_c']},
    'clima_gva': {'token': 'KUNNA_TOKEN_CLIMA_GVA', 'interval': 60,
          'ids': ['mh03014009'], 'magnitudes': ['Temp.']},
}

MODEL_PATH = Path(os.environ.get('MODEL_PATH', '/app/datos/modelo.joblib'))
IMPORT_DIR = Path(os.environ.get('IMPORT_DIR','/app/datos/import'))

def source_priority(source, magnitude):
    # Historico fiable preferido en indice/variables ambientales; API para el resto.
    if magnitude in ('comfort_index','CO2','Temperatura','Humedad'):
        return 20 if source == 'csv' else 10
    return 20 if source == 'api' else 10
