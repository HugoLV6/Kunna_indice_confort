"""Puente JSON para Node.js. No abre ningún puerto ni ejecuta un servidor HTTP."""
import contextlib
import json
import logging
import sys
from pydantic import BaseModel, ValidationError
from db import get_stats, engine
from config import MODEL_PATH, ROOMS

logging.basicConfig(level=logging.INFO,format='%(levelname)s %(message)s')

class WorkerError(Exception):
    def __init__(self,status,detail):
        self.status=status
        self.detail=detail

class RunOptions(BaseModel):
    full:bool=False
    lookback_days:int=4

def model_status():
    if not MODEL_PATH.is_file():return {'entrenado':False}
    from predict import get_artifact
    try:
        a=get_artifact()
        return {'entrenado':True,'version':a['version'],'nombre':a['nombre'],
                'grupo':a['grupo'],'mae_cv':a['mae_cv'],
                'columnas':a['columnas'],'filas':a['filas']}
    except Exception as ex:
        return {'entrenado':False,'error':str(ex)}


def dataset_example():
    """Una fila real aleatoria de MySQL, con NULL conservados."""
    from sqlalchemy import select, func, or_, and_
    from db import hourly
    from config import ROOMS
    fields=['co2','temperatura_interior','humedad_interior','temperatura_exterior',
            'wifi_conexiones_medias_por_ap','entradas_indice','salidas_indice']
    e=engine()
    aleatorio=func.rand() if e.dialect.name in ('mysql','mariadb') else func.random()
    stmt=(select(hourly)
        .where(hourly.c.comfort_index.isnot(None),
            hourly.c.sigua.in_(list(ROOMS)),
            or_(hourly.c.co2.isnot(None),
                hourly.c.temperatura_interior.isnot(None),
                hourly.c.humedad_interior.isnot(None)),
            or_(hourly.c.co2.is_(None),and_(hourly.c.co2>=250,hourly.c.co2<=5000)),
            or_(hourly.c.temperatura_interior.is_(None),and_(hourly.c.temperatura_interior>=0,hourly.c.temperatura_interior<=50)),
            or_(hourly.c.humedad_interior.is_(None),and_(hourly.c.humedad_interior>=0,hourly.c.humedad_interior<=100)),
            or_(hourly.c.temperatura_exterior.is_(None),and_(hourly.c.temperatura_exterior>=-30,hourly.c.temperatura_exterior<=60)),
            or_(hourly.c.wifi_conexiones_medias_por_ap.is_(None),hourly.c.wifi_conexiones_medias_por_ap>=0),
            or_(hourly.c.entradas_indice.is_(None),hourly.c.entradas_indice>=0),
            or_(hourly.c.salidas_indice.is_(None),hourly.c.salidas_indice>=0))
        .order_by(aleatorio).limit(1))
    try:
        with e.connect() as conn:
            record=conn.execute(stmt).mappings().first()
    except Exception:
        logging.exception('No se pudo recuperar el ejemplo del dataset')
        raise WorkerError(503,'No se pudo consultar la base de datos')
    if record is None:
        raise WorkerError(404,'No hay registros con mediciones ambientales en MySQL')
    return {
        'entrada':{'sigua':record['sigua'],'hora':int(record['hora']),
                   **{key:float(record[key]) if record[key] is not None else None
                      for key in fields}},
        'registro':{'fecha':record['fecha'],'zona':record['zona'],
                    'comfort_index_real':float(record['comfort_index'])}
    }


def dispatch(role,operation,payload):
    if operation=='stats':
        try:return get_stats()
        except Exception as ex:raise WorkerError(503,f'Base no disponible: {type(ex).__name__}')
    if operation=='model':return model_status()
    if operation=='run' and role in ('preprocessor','trainer'):
        options=RunOptions.model_validate(payload)
        if role=='preprocessor':
            from preprocess import run
            return run(full=options.full,lookback_days=options.lookback_days)
        from train import run
        return run()
    if role=='predictor' and operation=='example':return dataset_example()
    if role=='predictor' and operation=='predict':
        from predict import Input,run
        return run(Input.model_validate(payload))
    raise WorkerError(404,'Operación no disponible en este servicio')

def main():
    try:
        role,operation=sys.argv[1:3]
        payload=json.load(sys.stdin)
        # Reservar stdout para una única respuesta JSON; los logs van a stderr.
        with contextlib.redirect_stdout(sys.stderr):
            result=dispatch(role,operation,payload)
        answer={'status':200,'data':result}
    except ValidationError as ex:
        answer={'status':422,'data':{'detail':json.loads(ex.json(include_url=False,include_context=False))}}
    except WorkerError as ex:
        answer={'status':ex.status,'data':{'detail':ex.detail}}
    except FileNotFoundError as ex:
        answer={'status':503,'data':{'detail':str(ex)}}
    except Exception as ex:
        logging.exception('Fallo en el servicio Python')
        answer={'status':500,'data':{'detail':f'{type(ex).__name__}: {ex}'}}
    print(json.dumps(answer,ensure_ascii=True,allow_nan=False),flush=True)

if __name__=='__main__':main()
