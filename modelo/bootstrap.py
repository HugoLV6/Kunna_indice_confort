"""Carga inicial: los 9 CSV de datos_unificados y/o dataset_confort_1h.csv."""
import math
from datetime import timezone
import pandas as pd
from sqlalchemy import select
from config import FILES, ROOMS, SENSORS, IMPORT_DIR, source_priority
from db import upsert_raw, upsert_hourly, get_stats

UID_ROOM={uid: v['sigua'] for source in SENSORS.values() for uid,v in source.items()}
NUMERICS=['comfort_index','co2','temperatura_interior','humedad_interior',
          'temperatura_exterior','entradas_indice','salidas_indice',
          'balance_entradas_salidas','wifi_conexiones_medias_por_ap']

def to_float(x):
    try:
        v=float(x)
        return v if math.isfinite(v) else None
    except (ValueError,TypeError):return None

def import_raw():
    folder=IMPORT_DIR/'datos_unificados'
    found=0
    for filename,(source,mag) in FILES.items():
        path=folder/filename
        if not path.is_file():continue
        found+=1; done=0
        for chunk in pd.read_csv(path,encoding='utf-8-sig',chunksize=25000,low_memory=False,
                                 dtype={'uid':str,'sigua':str,'sigua_estancia':str}):
            required={'timestamp','uid','value'}
            if not required.issubset(chunk):
                raise ValueError(f'{filename}: faltan columnas {required-set(chunk)}')
            chunk['utc']=pd.to_datetime(chunk['timestamp'],utc=True,errors='coerce',format='mixed').dt.floor('15min' if source not in ('clima','clima_gva') else 'h')
            chunk['valor']=pd.to_numeric(chunk['value'],errors='coerce')
            chunk=chunk[chunk.utc.notna() & chunk.valor.notna() & chunk.uid.notna()]
            if chunk.empty:continue
            rows=[]
            for row in chunk.itertuples(index=False):
                d=row._asdict();uid=str(d['uid'])
                sigua=d.get('sigua_estancia') if source in ('biblioteca_interior','conteo_biblioteca') else d.get('sigua')
                if not isinstance(sigua,str) or sigua not in ROOMS:
                    sigua=UID_ROOM.get(uid,'EXTERIOR' if source in ('clima','clima_gva') else '')
                if sigua not in ROOMS and sigua!='EXTERIOR':continue
                raw_source=(source if source!='clima' else ('clima_gva' if uid.lower()=='mh03014009' else 'clima'))
                raw_mag=('Temp.' if raw_source=='clima_gva' else mag)
                t=d['utc'].to_pydatetime().replace(tzinfo=None)
                rows.append({'fuente':raw_source,'magnitud':raw_mag,'dispositivo':uid,
                             'instante_utc':t,'sigua':sigua,'valor':float(d['valor']),
                             'procedencia':'csv','prioridad':source_priority('csv',raw_mag)})
            # Los CSV ya vienen unificados, pero se protege contra duplicados en el lote.
            rows=list({(r['fuente'],r['magnitud'],r['dispositivo'],r['instante_utc']):r for r in rows}.values())
            done+=upsert_raw(rows)
        print(f'{filename}: {done:,} mediciones importadas/actualizadas',flush=True)
    if not found:print('No se han encontrado CSV en datos/import/datos_unificados/',flush=True)

def import_hourly():
    path=IMPORT_DIR/'dataset_confort_1h.csv'
    if not path.is_file():
        print('Sin dataset horario opcional (se puede generar desde los CSV).',flush=True)
        return
    total=0
    for chunk in pd.read_csv(path,encoding='utf-8-sig',chunksize=5000,low_memory=False):
        required={'intervalo_inicio_utc','sigua','zona','hora','fecha'}
        if not required.issubset(chunk):raise ValueError(f'Dataset horario: faltan {required-set(chunk)}')
        ts=pd.to_datetime(chunk['intervalo_inicio_utc'],utc=True,format='mixed',errors='raise')
        rows=[]
        for i,d in enumerate(chunk.to_dict('records')):
            if str(d['sigua']) not in ROOMS:continue
            r={'hora_utc':ts.iloc[i].to_pydatetime().replace(tzinfo=None),
               'sigua':str(d['sigua']),'zona':ROOMS[str(d['sigua'])],
               'fecha':str(d['fecha']),'hora':int(d['hora'])}
            r.update({k:to_float(d.get(k)) for k in NUMERICS})
            rows.append(r)
        total+=upsert_hourly(rows)
    print(f'Dataset horario: {total:,} observaciones importadas.',flush=True)

if __name__=='__main__':
    import_raw()
    import_hourly()
    print('Base de datos:',get_stats(),flush=True)
