"""Preprocesamiento horario como Colab 01U: etiqueta real, predictores NaN permitidos."""
import os
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
from sqlalchemy import select, func
from config import ROOMS, SENSORS
from db import raw, engine, upsert_hourly

MIN_QUARTERS_INDEX=4
MIN_QUARTERS_OPTIONAL=3
MIN_FRACTION_SENSORS=.75
EXPECTED={sig:sum(v['sigua']==sig for v in SENSORS['biblioteca_interior'].values()) for sig in ROOMS}
NUMERIC=['comfort_index','co2','temperatura_interior','humedad_interior',
         'temperatura_exterior','entradas_indice','salidas_indice','balance_entradas_salidas',
         'wifi_conexiones_medias_por_ap']

def valid_value(name,v):
    bounds={'comfort_index':(0,1),'CO2':(250,5000),'Temperatura':(0,50),'Humedad':(0,100)}
    if name in bounds:return bounds[name][0]<=v<=bounds[name][1]
    return np.isfinite(v)

def maybe_merge(base,side):
    if side is None or side.empty:return base
    return base.merge(side,on=['hora_utc','sigua'],how='left',validate='one_to_one')

def transform(measures): 
    """Funcion testeable sin MySQL. Recibe todas las mediciones que previamente se han extraído de MySQL ."""
    if measures.empty:return pd.DataFrame()
    d=measures.copy()
    d['instante_utc']=pd.to_datetime(d['instante_utc'],utc=True)  #Convierte las fechas a un formato temporal común UTC y los valores a formato numérico.
    d['valor']=pd.to_numeric(d['valor'],errors='coerce')   #Después elimina los registros que tienen valores nulos o infinitos.
    d=d.loc[d['valor'].notna() & np.isfinite(d['valor'])].copy()
    d['hora_utc']=d.instante_utc.dt.floor('h')
    d['quarter']=d.instante_utc.dt.floor('15min')

    a=d[d.fuente.eq('biblioteca_interior') & d.sigua.isin(ROOMS)].copy()
    if a.empty or not a.magnitud.eq('comfort_index').any():return pd.DataFrame()
    for mag in ['comfort_index','CO2','Temperatura','Humedad']:
        mask=a.magnitud.eq(mag)
        if mask.any():a=a.loc[~mask|a.valor.between(*{'comfort_index':(0,1),'CO2':(250,5000),'Temperatura':(0,50),'Humedad':(0,100)}[mag])] #filtra valores fuera de rango
    # Cuartos por sensor: cuando falta humedad, se conserva la etiqueta.
    pivot=(a.pivot_table(index=['quarter','sigua','dispositivo'],columns='magnitud',
                         values='valor',aggfunc='mean').reset_index())
    for mag in ['comfort_index','CO2','Temperatura','Humedad']:
        if mag not in pivot:pivot[mag]=np.nan
    pivot['hora_utc']=pivot.quarter.dt.floor('h')
    piv=pivot[pivot.comfort_index.notna()]
    if piv.empty:return pd.DataFrame() #agrupa por hora y sala, promedia las medidas de cada sensor y descarta los sensores que no tienen suficientes cuartos con índice de confort.
    sensors=(piv.groupby(['hora_utc','sigua','dispositivo'],as_index=False)
              .agg(comfort_index=('comfort_index','mean'),co2=('CO2','mean'),
                   temperatura_interior=('Temperatura','mean'),humedad_interior=('Humedad','mean'),
                   cuartos=('quarter','nunique'),distintos=('comfort_index','nunique')))
    sensors=sensors[sensors.cuartos>=MIN_QUARTERS_INDEX]
    sensors=sensors[~(sensors.comfort_index.eq(0)&sensors.distintos.eq(1))]
    if sensors.empty:return pd.DataFrame()
    salas=sensors.groupby(['hora_utc','sigua'],as_index=False).agg(
        comfort_index=('comfort_index','mean'),co2=('co2','mean'),
        temperatura_interior=('temperatura_interior','mean'),
        humedad_interior=('humedad_interior','mean'),
        sensores=('dispositivo','nunique'))
    salas=salas[salas.sensores/salas.sigua.map(EXPECTED)>=MIN_FRACTION_SENSORS].copy()
    if salas.empty:return pd.DataFrame()

    def movement(mag,col):
        m=d[d.fuente.eq('conteo_biblioteca') & d.magnitud.eq(mag) & d.sigua.isin(ROOMS)]
        if m.empty:return None
        # Suma de valores medios por intervalos; NO representa necesariamente personas exactas.
        s=m.groupby(['hora_utc','sigua','dispositivo'],as_index=False).agg(
            val=('valor','sum'),quarters=('quarter','nunique'))
        s=s[s.quarters>=MIN_QUARTERS_OPTIONAL]
        if s.empty:return None
        return s.groupby(['hora_utc','sigua'],as_index=False).agg(**{col:('val','sum')})

    salas=maybe_merge(salas,movement('in','entradas_indice'))
    salas=maybe_merge(salas,movement('out','salidas_indice'))
    for col in ['entradas_indice','salidas_indice']:
        if col not in salas:salas[col]=np.nan
    salas['balance_entradas_salidas']=salas.entradas_indice-salas.salidas_indice

    w=d[d.fuente.eq('wifi') & d.magnitud.eq('connections') & d.sigua.isin(ROOMS)]
    if not w.empty:
        ap=w.groupby(['hora_utc','sigua','dispositivo'],as_index=False).agg(
            val=('valor','mean'),quarters=('quarter','nunique'))
        ap=ap[ap.quarters>=MIN_QUARTERS_OPTIONAL]
        if not ap.empty:
            salas=maybe_merge(salas,ap.groupby(['hora_utc','sigua'],as_index=False).agg(
                wifi_conexiones_medias_por_ap=('val','mean')))
    if 'wifi_conexiones_medias_por_ap' not in salas:salas['wifi_conexiones_medias_por_ap']=np.nan

    ext=d[d.fuente.isin(['clima','clima_gva']) & d.magnitud.isin(['Temp.','temp_c'])].copy()
    if not ext.empty:
        ext['prioridad']=ext.dispositivo.map({'jardinua':0,'mh03014009':1}).fillna(99)
        ext=(ext.sort_values(['hora_utc','prioridad']).drop_duplicates(['hora_utc']))
        salas=salas.merge(ext[['hora_utc','valor']].rename(columns={'valor':'temperatura_exterior'}),
                          on='hora_utc',how='left',validate='many_to_one')
    if 'temperatura_exterior' not in salas:salas['temperatura_exterior']=np.nan

    local=salas.hora_utc.dt.tz_convert('Europe/Madrid')
    salas['zona']=salas.sigua.map(ROOMS)
    salas['fecha']=local.dt.strftime('%Y-%m-%d')
    salas['hora']=local.dt.hour.astype(int)
    return salas[['hora_utc','sigua','zona','fecha','hora']+NUMERIC].sort_values(['hora_utc','sigua']).copy()

def run(full=False,lookback_days=4):
    e=engine()
    with e.connect() as con:
        first=con.execute(select(func.min(raw.c.instante_utc))).scalar_one()
    if first is None:return {'estado':'sin_mediciones','filas':0}
    now=datetime.now(timezone.utc).replace(tzinfo=None)
    if full:
        start=first.replace(minute=0,second=0,microsecond=0)
    else:
        start=(now-timedelta(days=max(1,int(lookback_days)))).replace(minute=0,second=0,microsecond=0)
    with e.connect() as conn:
        stmt=select(raw.c.fuente,raw.c.magnitud,raw.c.dispositivo,raw.c.instante_utc,
                    raw.c.sigua,raw.c.valor).where(raw.c.instante_utc>=start)
        d=pd.read_sql(stmt,conn)
    hourly_data=transform(d)
    if hourly_data.empty:
        return {'estado':'sin_horas_con_indice','desde_utc':start.isoformat(),'filas':0}
    rows=[]
    for r in hourly_data.to_dict('records'):
        out={'hora_utc':r['hora_utc'].to_pydatetime().replace(tzinfo=None),
             'sigua':r['sigua'],'zona':r['zona'],'fecha':r['fecha'],'hora':int(r['hora'])}
        for name in NUMERIC:
            v=r[name]
            out[name]=float(v) if pd.notna(v) and np.isfinite(v) else None
        rows.append(out)
    upsert_hourly(rows)
    return {'estado':'ok','filas_horarias':len(rows),
            'desde_utc':str(hourly_data.hora_utc.min()),
            'hasta_utc':str(hourly_data.hora_utc.max()),
            'sin_humedad':int(hourly_data.humedad_interior.isna().sum())}
