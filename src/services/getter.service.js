const path = require('path');
const fs = require('fs');
const mysql = require('mysql2/promise');

const KUNNA_URL = process.env.KUNNA_URL || 'https://api.kunna.io/openapi/measurements/query/data/aggregation';
const SENSORES = JSON.parse(fs.readFileSync(path.join(__dirname, '../../modelo/sensores.json'),'utf8'));
const SOURCES = { // cada fuente tiene su propio token y lista de magnitudes e ids
  biblioteca_interior: {token:process.env.KUNNA_TOKEN_BIBLIOTECA_INTERIOR || process.env.TOKEN,
    magnitudes:['comfort_index','CO2','Temperatura','Humedad'], minutos:15,
    ids:Object.keys(SENSORES.biblioteca_interior)},
  conteo_biblioteca: {token:process.env.KUNNA_TOKEN_CONTEO_BIBLIOTECA,
    magnitudes:['in','out','capacity'], minutos:15, ids:Object.keys(SENSORES.conteo_biblioteca)},
  wifi: {token:process.env.KUNNA_TOKEN_WIFI,
    magnitudes:['connections'], minutos:15, ids:Object.keys(SENSORES.wifi)},
  clima: {token:process.env.KUNNA_TOKEN_CLIMA,
    magnitudes:['temp_c'], minutos:60, ids:['jardinua']},
  clima_gva: {token:process.env.KUNNA_TOKEN_CLIMA_GVA,
    magnitudes:['Temp.'], minutos:60, ids:['mh03014009']}
};
const pool = mysql.createPool({
  host:process.env.MYSQL_HOST || 'db', port:Number(process.env.MYSQL_PORT || 3306),
  user:process.env.MYSQL_USER || 'kunna', password:process.env.MYSQL_PASSWORD || '',
  database:process.env.MYSQL_DATABASE || 'kunna',
  timezone:'Z',dateStrings:true,waitForConnections:true,connectionLimit:4
});
function parseUtc(x) {
  const d = new Date(x);
  if(Number.isNaN(d.getTime())) throw new Error('Fecha UTC no válida: ' + x);
  return d;
}
function utcSql(d) { return d.toISOString().slice(0,19).replace('T',' '); }
function iso(d) {return d.toISOString().slice(0,19)+'Z';}
function maxDate(a,b){return new Date(Math.max(a.getTime(),b.getTime()));}
function minDate(a,b){return new Date(Math.min(a.getTime(),b.getTime()));}
const addMs=(a,n)=>new Date(a.getTime()+n);
const hourMs=3600000, dayMs=24*hourMs;

// Kunna devuelve medias agrupadas en 15 o 60 minutos, igual que los CSV nuevos del Colab.
async function consultarKunna(source,conf,desde,hasta,profundidad=0) {
  const body = {
    time_range:{start:iso(desde),end:iso(hasta)},
    aggregation:{operations:'avg',interval_minutes:conf.minutos,group_by:'device_id'},
    filters:[{field:'device_id',values:conf.ids},{field:'magnitude',values:conf.magnitudes}],
    export_format:'json'
  };
  try { 
    const response=await fetch(KUNNA_URL,{ 
      method:'POST',headers:{'content-type':'application/json','accept':'application/json','x-token-open-api':conf.token},
      body:JSON.stringify(body),signal:AbortSignal.timeout(60000),redirect:'manual'
    });
    if(response.status===401||response.status===403)throw new Error(`${source}: token rechazado (HTTP ${response.status})`);
    if(!response.ok){
      const err=new Error(`${source}: Kunna HTTP ${response.status}`);
      err.retryable=[408,413,429,500,502,503,504].includes(response.status);
      throw err;
    }
    const data=await response.json();
    if(!Array.isArray(data?.data?.records))throw new Error(`${source}: formato inesperado de Kunna`);
    if(data.data.has_more||data.data.next_cursor||data.data.next_page)
      throw new Error(`${source}: paginación inesperada; no se guardan datos parciales`);
    return data.data.records;
  }catch(error){
    if(error.message.includes('token rechazado') || error.message.includes('formato inesperado') || error.message.includes('paginación'))throw error;
    const span=hasta.getTime()-desde.getTime();
    const divisible=span >= 2*conf.minutos*60000 && profundidad<12;
    if(!divisible || (error.retryable===false))throw error;
    const half=Math.floor(span/(2*conf.minutos*60000))*conf.minutos*60000;
    const mid=addMs(desde,half);
    if(mid<=desde||mid>=hasta)throw error;
    const a=await consultarKunna(source,conf,desde,mid,profundidad+1);
    const b=await consultarKunna(source,conf,mid,hasta,profundidad+1);
    return [...a,...b];
  }
}
function normalizar(source,conf,records,desde,hasta){
  const repetidos=new Map(), conflictivos=new Set();
  let fuera=0,invalidos=0;
  for(const r of records){
    const uid=String(r.device_id || ''), mag=String(r.magnitude || '');
    if(!conf.ids.includes(uid)||!conf.magnitudes.includes(mag)){invalidos++;continue;}
    const t=new Date(r.timestamp);
    const value=Number(r.value);
    if(!Number.isFinite(t.getTime()) || !Number.isFinite(value)){invalidos++;continue;}
    if(t<desde||t>=hasta){fuera++;continue;}
    const minutes=t.getUTCMinutes();
    if(t.getUTCSeconds()!==0 || minutes%conf.minutos!==0){invalidos++;continue;}
    const key=`${uid}|${mag}|${iso(t)}`;
    if(conflictivos.has(key))continue;
    if(repetidos.has(key) && Math.abs(repetidos.get(key).value-value)>1e-8){
      conflictivos.add(key);repetidos.delete(key);continue;
    }
    const sigua=SENSORES[source]?.[uid]?.sigua || 'EXTERIOR';
    repetidos.set(key,{fuente:source,magnitud:mag,dispositivo:uid,
      instante:utcSql(t),sigua,valor:value,prioridad:10});
  }
  return {rows:[...repetidos.values()],incidencias:{fuera_de_ventana:fuera,invalidos,
     claves_ambiguas:conflictivos.size}};
}
async function guardarLote(connection,source,rows,end){
  await connection.beginTransaction();
  try{
    const sql=`INSERT INTO mediciones
      (fuente,magnitud,dispositivo,instante_utc,sigua,valor,prioridad,procedencia)
      VALUES (?,?,?,?,?,?,?,'api')
      ON DUPLICATE KEY UPDATE
      valor=IF(VALUES(prioridad)>=prioridad, VALUES(valor), valor),
      sigua=IF(VALUES(prioridad)>=prioridad, VALUES(sigua), sigua),
      procedencia=IF(VALUES(prioridad)>=prioridad, VALUES(procedencia), procedencia),
      prioridad=GREATEST(VALUES(prioridad), prioridad)`;
    for(const r of rows)await connection.execute(sql,[r.fuente,r.magnitud,r.dispositivo,r.instante,r.sigua,r.valor,r.prioridad]);
    await connection.execute(`INSERT INTO estado_getter(fuente,hasta_utc) VALUES (?,?)
      ON DUPLICATE KEY UPDATE hasta_utc=VALUES(hasta_utc)`,[source,utcSql(end)]);
    await connection.commit();
  }catch(e){await connection.rollback();throw e;}
}
async function actualizar() {
  const now=new Date(); now.setUTCMinutes(0,0,0);
  const limite=process.env.TIME_END ? minDate(parseUtc(process.env.TIME_END),addMs(now,-2*hourMs)) : addMs(now,-2*hourMs);
  const inicial=parseUtc(process.env.TIME_START || '2026-03-09T00:00:00Z');
  const solape=Math.max(0,Number(process.env.GETTER_OVERLAP_HOURS || 48))*hourMs;
  const maxDias=Math.max(1,Number(process.env.GETTER_MAX_DAYS_PER_RUN || 7));
  const report={};
  for(const [source,conf] of Object.entries(SOURCES)) {
    if(!conf.token){report[source]={estado:'sin_token'};continue;}
    const connection=await pool.getConnection();
    try{
      const [state]=await connection.query('SELECT hasta_utc FROM estado_getter WHERE fuente=?',[source]);
      const [last]=await connection.query('SELECT MAX(instante_utc) AS ultima FROM mediciones WHERE fuente=?',[source]);
      const cursor=state.length?parseUtc(state[0].hasta_utc.replace(' ','T')+'Z'):null;
      const ultima=last[0].ultima?parseUtc(last[0].ultima.replace(' ','T')+'Z'):null;
      let desde=maxDate(inicial,addMs(cursor||ultima||inicial,-solape));
      if(!cursor&&!ultima)desde=inicial;
      const stop=minDate(limite,addMs(desde,maxDias*dayMs));
      if(desde>=stop){report[source]={estado:'al_dia',hasta:iso(limite)};continue;}
      let n=0,lotes=0,amb=0,fuera=0;
      while(desde<stop){
        const hasta=minDate(stop,addMs(desde,dayMs));
        const records=await consultarKunna(source,conf,desde,hasta);
        const parsed=normalizar(source,conf,records,desde,hasta);
        await guardarLote(connection,source,parsed.rows,hasta);
        n+=parsed.rows.length;lotes++;amb+=parsed.incidencias.claves_ambiguas;
        fuera+=parsed.incidencias.fuera_de_ventana;
        desde=hasta;
      }
      report[source]={estado:'ok',registros:n,lotes,hasta:iso(desde),duplicados_ambiguos:amb,fuera_de_ventana:fuera};
    }catch(error){
      // Nunca imprimir tokens ni el contenido de las cabeceras.
      console.error(`Kunna ${source}:`,error.message);
      report[source]={estado:'error',mensaje:error.message};
    }finally{connection.release();}
  }
  return report;
}

let ocupado=false;
async function stats() {
  const [a]=await pool.query('SELECT COUNT(*) AS mediciones FROM mediciones');
  const [b]=await pool.query('SELECT COUNT(*) AS horas_sala, COUNT(comfort_index) AS horas_con_indice FROM datos_horarios');
  return {...a[0],...b[0]};
}
async function run() {
  if(ocupado) { const e=new Error('Ya hay una actualización en curso'); e.status=409; throw e; }
  ocupado=true;
  try { return await actualizar(); } finally { ocupado=false; }
}
module.exports={stats,run};
