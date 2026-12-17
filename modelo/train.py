"""Entrenador: HistGradientBoosting; misma imputacion durante aprendizaje e inferencia."""
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from config import MODEL_PATH
from db import engine, hourly, models

BASE=['co2','temperatura_interior','humedad_interior','zona','hora']
GROUPS={
 'ambiental':BASE,
 'ambiental_exterior':BASE+['temperatura_exterior'],
 'ambiental_movimiento':BASE+['entradas_indice','salidas_indice','balance_entradas_salidas'],
 'ambiental_wifi_movimiento':BASE+['temperatura_exterior',
       'wifi_conexiones_medias_por_ap','entradas_indice','salidas_indice','balance_entradas_salidas'],
}
PARAMS=[
 dict(max_iter=130,learning_rate=.06,max_leaf_nodes=15,min_samples_leaf=20,l2_regularization=.05),
 dict(max_iter=220,learning_rate=.045,max_leaf_nodes=18,min_samples_leaf=20,l2_regularization=.1),
]

def pipeline(columns,params):
    nums=[c for c in columns if c!='zona']
    pre=ColumnTransformer([
       ('numericas',SimpleImputer(strategy='median',add_indicator=True,keep_empty_features=True),nums),
       ('zona',OneHotEncoder(handle_unknown='ignore',sparse_output=False),['zona'])
    ],remainder='drop',sparse_threshold=0.)
    return Pipeline([('preprocesador',pre),
          ('modelo',HistGradientBoostingRegressor(random_state=42,**params))])

def metrics(y,p):
    p=np.clip(np.asarray(p,dtype=float),0,1)
    return {'mae':float(mean_absolute_error(y,p)),
            'rmse':float(np.sqrt(mean_squared_error(y,p))),
            'r2':float(r2_score(y,p))}

def prepare(df):
    require={'fecha','hora','zona','comfort_index'}|set(sum(GROUPS.values(),[]))
    missing=require-set(df)
    if missing:raise ValueError(f'Columnas ausentes en datos_horarios: {sorted(missing)}')
    x=df.copy()
    # SQLAlchemy puede devolver etiquetas quoted_name: convertirlas a str normal.
    # scikit-learn necesita nombres de columnas de tipo str para ColumnTransformer.
    x.columns = [str(col) for col in x.columns]
    x['fecha']=pd.to_datetime(x['fecha'],errors='raise')
    x['comfort_index']=pd.to_numeric(x['comfort_index'],errors='coerce')
    x=x[x.comfort_index.between(0,1)].copy()
    for c in set(sum(GROUPS.values(),[])) - {'zona'}:
        x[c]=pd.to_numeric(x[c],errors='coerce')
    x['zona']=x.zona.astype(str)
    x=x.sort_values(['fecha','hora','zona']).reset_index(drop=True)
    if x.empty:raise ValueError('No hay horas con comfort_index para entrenar')
    return x

def fit_models(df,save_path=None):
    d=prepare(df)
    days=np.array(sorted(d.fecha.unique()))
    if len(days)<45:raise ValueError('Hace falta un historico de al menos 45 dias con indice real.')
    cutoff=int(len(days)*.85)
    dev_days=days[:cutoff]
    dev=d[d.fecha.isin(dev_days)]
    test=d[d.fecha.isin(days[cutoff:])]
    n_split=4
    window=28 if len(dev_days)>=170 else max(5,min(14,len(dev_days)//7))
    if len(dev_days)<=n_split*window+1:
        raise ValueError('No hay suficientes dias para la validacion temporal.')
    cv=TimeSeriesSplit(n_splits=n_split,test_size=window,gap=1)
    splits=list(cv.split(dev_days))
    results=[]
    for group,columns in GROUPS.items():
        for pi,params in enumerate(PARAMS):
            maes=[]; rmses=[]
            for i_train,i_val in splits:
                tr=dev[dev.fecha.isin(dev_days[i_train])]
                va=dev[dev.fecha.isin(dev_days[i_val])]
                model=pipeline(columns,params)
                model.fit(tr[columns],tr.comfort_index)
                scores=metrics(va.comfort_index,model.predict(va[columns]))
                maes.append(scores['mae']);rmses.append(scores['rmse'])
            results.append({'grupo':group,'parametros':pi,'mae_cv':float(np.mean(maes)),
                            'rmse_cv':float(np.mean(rmses)),
                            'num_variables':len(columns)})
    ranked=sorted(results,key=lambda r:r['mae_cv'])
    minimum=ranked[0]['mae_cv']
    # Si hay mejora minuscula, elegir menos entradas para el formulario.
    comparable=[r for r in results if r['mae_cv']<=minimum+.0005]
    best=sorted(comparable,key=lambda r:(r['num_variables'],r['mae_cv']))[0]
    columns=GROUPS[best['grupo']]
    params=PARAMS[best['parametros']]
    model=pipeline(columns,params)
    model.fit(dev[columns],dev.comfort_index)
    test_scores=metrics(test.comfort_index,model.predict(test[columns]))
    # Modelo operativo definitivo reentrenado con todo el historico.
    model.fit(d[columns],d.comfort_index)
    version=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    artifact={'modelo':model,'version':version,'nombre':'HistGradientBoosting',
              'grupo':best['grupo'],'columnas':columns,
              'mae_cv':best['mae_cv'],'rmse_cv':best['rmse_cv'],
              'test_pre_reentrenamiento':test_scores,
              'filas':len(d),'dias':len(days),
              'comparacion':sorted(results,key=lambda r:r['mae_cv'])}
    if save_path:
        path=Path(save_path);path.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent,suffix='.joblib',delete=False) as f:
            temporary=Path(f.name)
        try:
            joblib.dump(artifact,temporary)
            os.replace(temporary,path)
        finally:
            temporary.unlink(missing_ok=True)
        # Metricas legibles junto al modelo.
        public={k:v for k,v in artifact.items() if k!='modelo'}
        path.with_suffix('.json').write_text(json.dumps(public,ensure_ascii=False,indent=2),encoding='utf-8')
    return artifact

def run():
    with engine().connect() as con:
        d=pd.read_sql(select(hourly),con)
    artifact=fit_models(d,MODEL_PATH)
    with engine().begin() as con:
        stmt=mysql_insert(models).values(version=artifact['version'],
               entrenado_utc=datetime.now(timezone.utc).replace(tzinfo=None),
               nombre=artifact['nombre'],variables=artifact['columnas'],
               mae_cv=artifact['mae_cv'],mae_test=artifact['test_pre_reentrenamiento']['mae'],
               filas=artifact['filas'])
        con.execute(stmt.on_duplicate_key_update(filas=stmt.inserted.filas))
    return {'estado':'ok','version':artifact['version'],'modelo':artifact['nombre'],
            'grupo':artifact['grupo'],'columnas':artifact['columnas'],
            'mae_cv':artifact['mae_cv'],
            'test_anterior_reentrenamiento':artifact['test_pre_reentrenamiento'],
            'observaciones':artifact['filas'],'dias':artifact['dias'],
            'comparacion':artifact['comparacion']}
