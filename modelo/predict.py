"""Prediccion de confort (sin entrenar en las peticiones del HTML)."""
from datetime import datetime,timezone
import json
import math
from typing import Optional
import joblib
import numpy as np
import pandas as pd
from pydantic import BaseModel,Field,model_validator
from sqlalchemy import insert
from config import ROOMS,MODEL_PATH
from db import engine,predictions

class Input(BaseModel):   #los nombres de los campos deben coincidir con los del formulario HTML
    sigua:str
    hora:int=Field(ge=0,le=23)
    co2:float|None=Field(default=None,ge=250,le=5000)
    temperatura_interior:float|None=Field(default=None,ge=0,le=50)
    humedad_interior:float|None=Field(default=None,ge=0,le=100)
    temperatura_exterior:float|None=Field(default=None,ge=-30,le=60)
    wifi_conexiones_medias_por_ap:float|None=Field(default=None,ge=0)
    entradas_indice:float|None=Field(default=None,ge=0)
    salidas_indice:float|None=Field(default=None,ge=0)

    @model_validator(mode='after')
    def valid(self):
        if self.sigua not in ROOMS:raise ValueError('Sala no reconocida')
        if all(getattr(self,k) is None for k in ('co2','temperatura_interior','humedad_interior')):
            raise ValueError('Indica al menos una medida ambiental interior')
        return self

def get_artifact():  #carga el modelo y las columnas guardadas en el entrenamiento, o None si no existe
    if not MODEL_PATH.is_file():return None
    a=joblib.load(MODEL_PATH)
    if not isinstance(a,dict) or 'modelo' not in a or 'columnas' not in a:
        raise RuntimeError('El modelo guardado no es compatible con este predictor.')
    return a

def predict_value(payload:Input,artifact): # prepara los datos y hace la prediccion
    v=payload.model_dump()
    v['zona']=ROOMS[v.pop('sigua')]
    v['balance_entradas_salidas']=(v['entradas_indice']-v['salidas_indice']
       if v['entradas_indice'] is not None and v['salidas_indice'] is not None else None)
    # Exactamente las columnas y el preprocesador que se guardaron en el entrenamiento.
    frame=pd.DataFrame([{k:v.get(k) for k in artifact['columnas']}],columns=artifact['columnas'])
    pred=float(np.clip(artifact['modelo'].predict(frame)[0],0,1))
    return {'comfort_index_estimado':round(pred,5),
            'modelo':artifact['nombre'],'version':artifact['version'],
            'variables_usadas':artifact['columnas'],
            'variables_sin_dato':[k for k in artifact['columnas'] if k!='zona' and pd.isna(v.get(k))],
            'mae_cv_modelo':round(float(artifact['mae_cv']),5),
            'nota':'El MAE es un promedio de validacion, no el error conocido de esta prediccion.'}

def run(payload:Input):
    artifact=get_artifact()
    if artifact is None:raise FileNotFoundError('Todavia no se ha entrenado un modelo. Ejecuta Entrenar.')
    result=predict_value(payload,artifact)
    with engine().begin() as con:
        con.execute(insert(predictions).values(
           instante_utc=datetime.now(timezone.utc).replace(tzinfo=None),sigua=payload.sigua,
           entrada=payload.model_dump(),valor_estimado=result['comfort_index_estimado'],
           modelo=result['version']))
    return result
