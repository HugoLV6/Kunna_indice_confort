"""Persistencia MySQL; UTC siempre en columnas DATETIME."""
import os
from datetime import datetime
from sqlalchemy import (create_engine, MetaData, Table, Column, String, DateTime, Float,
                        Integer, BigInteger, Text, JSON, select, func)
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy import case

meta = MetaData()
raw = Table('mediciones',meta,
    Column('fuente',String(32),primary_key=True),
    Column('magnitud',String(45),primary_key=True),
    Column('dispositivo',String(64),primary_key=True),
    Column('instante_utc',DateTime,primary_key=True),
    Column('sigua',String(20),nullable=False),
    Column('valor',Float,nullable=False),
    Column('prioridad',Integer,nullable=False),
    Column('procedencia',String(20),nullable=False))

hourly = Table('datos_horarios',meta,
    Column('hora_utc',DateTime,primary_key=True),
    Column('sigua',String(20),primary_key=True),
    Column('zona',String(75),nullable=False),
    Column('fecha',String(10),nullable=False),
    Column('hora',Integer,nullable=False),
    Column('comfort_index',Float),
    Column('co2',Float),
    Column('temperatura_interior',Float),
    Column('humedad_interior',Float),
    Column('temperatura_exterior',Float),
    Column('entradas_indice',Float),
    Column('salidas_indice',Float),
    Column('balance_entradas_salidas',Float),
    Column('wifi_conexiones_medias_por_ap',Float))

sync_state = Table('estado_getter',meta,
    Column('fuente',String(32),primary_key=True),
    Column('hasta_utc',DateTime,nullable=False))

models = Table('modelos',meta,
    Column('version',String(40),primary_key=True),
    Column('entrenado_utc',DateTime,nullable=False),
    Column('nombre',String(80),nullable=False),
    Column('variables',JSON,nullable=False),
    Column('mae_cv',Float),
    Column('mae_test',Float),
    Column('filas',Integer))

predictions = Table('predicciones',meta,
    Column('id',BigInteger,primary_key=True,autoincrement=True),
    Column('instante_utc',DateTime,nullable=False),
    Column('sigua',String(20),nullable=False),
    Column('entrada',JSON,nullable=False),
    Column('valor_estimado',Float,nullable=False),
    Column('modelo',String(40),nullable=False))

_ENGINE = None

def engine():
    global _ENGINE
    if _ENGINE is None:
        from urllib.parse import quote_plus
        user=os.environ.get('MYSQL_USER','kunna')
        password=quote_plus(os.environ.get('MYSQL_PASSWORD',''))
        host=os.environ.get('MYSQL_HOST','db')
        port=os.environ.get('MYSQL_PORT','3306')
        database=os.environ.get('MYSQL_DATABASE','kunna')
        _ENGINE=create_engine(f'mysql+pymysql://{user}:{password}@{host}:{port}/{database}?charset=utf8mb4',
                              pool_pre_ping=True,pool_recycle=1800)
        meta.create_all(_ENGINE)
    return _ENGINE

def upsert_raw(rows):
    if not rows:return 0
    table=raw
    with engine().begin() as conn:
        for start in range(0,len(rows),1000):
            b=rows[start:start+1000]
            stmt=mysql_insert(table).values(b)
            # Un dato de menor prioridad no pisa la observacion mas fiable.
            newer=stmt.inserted.prioridad>=table.c.prioridad
            conn.execute(stmt.on_duplicate_key_update(
                valor=case((newer,stmt.inserted.valor),else_=table.c.valor),
                prioridad=func.greatest(table.c.prioridad,stmt.inserted.prioridad),
                procedencia=case((newer,stmt.inserted.procedencia),else_=table.c.procedencia)))
    return len(rows)

def upsert_hourly(rows):
    if not rows:return 0
    with engine().begin() as conn:
        for i in range(0,len(rows),500):
            stmt=mysql_insert(hourly).values(rows[i:i+500])
            changes={c.name:getattr(stmt.inserted,c.name) for c in hourly.columns
                     if c.name not in ('hora_utc','sigua')}
            conn.execute(stmt.on_duplicate_key_update(**changes))
    return len(rows)

def get_stats():
    with engine().connect() as conn:
        n_raw=conn.execute(select(func.count()).select_from(raw)).scalar_one()
        n_h=conn.execute(select(func.count()).select_from(hourly)).scalar_one()
        n_y=conn.execute(select(func.count()).select_from(hourly).where(hourly.c.comfort_index.isnot(None))).scalar_one()
        return {'mediciones':n_raw,'horas_sala':n_h,'horas_con_indice':n_y}
