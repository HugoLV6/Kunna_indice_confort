const getenv = (name, fallback) => process.env[name] || fallback;
const GETTER = getenv('GETTER_URL', 'http://getter:4001');
const PRE = getenv('PREPROCESSOR_URL', 'http://preprocesador:8000');
const TRAINER = getenv('TRAINER_URL', 'http://entrenador:8000');
const PREDICTOR = getenv('PREDICTOR_URL', 'http://predictor:8000');
let busy = false;
let last = null;

async function call(base, path='/run', body={}) {
  const res = await fetch(base + path, {
    method:'POST', headers:{'content-type':'application/json'},
    body:JSON.stringify(body), signal:AbortSignal.timeout(30*60*1000)
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(`${path}: ${JSON.stringify(data.detail || data).slice(0,650)}`);
  return data;
}
async function perform(job) {
  if (busy) throw new Error('Ya hay otra operacion en curso.');
  busy=true;
  try {
    let answer;
    if (job === 'update') {
      const getter=await call(GETTER);
      const pre=await call(PRE,'/run',{full:false,lookback_days:4});
      answer={getter,preprocesamiento:pre};
    } else if (job === 'rebuild') {
      answer={preprocesamiento:await call(PRE,'/run',{full:true})};
    } else if (job === 'train') {
      answer={entrenamiento:await call(TRAINER)};
    } else {throw new Error('Operacion no reconocida');}
    last={accion:job,fecha:new Date().toISOString(),estado:'ok'};
    return {estado:'ok',...answer};
  } catch(e) {
    last={accion:job,fecha:new Date().toISOString(),estado:'error',mensaje:e.message};
    throw e;
  } finally {busy=false;}
}
function status(){return {ocupado:busy,ultima_operacion:last};}
function startSchedule(){
// Programacion automatica, sin arranque inmediato que interfiera con la importacion.
const mins=Math.max(5,Number(getenv('UPDATE_EVERY_MINUTES','60')));
if (getenv('AUTO_UPDATE','true').toLowerCase()==='true') {
  setInterval(()=>{if(!busy)perform('update').catch(e=>console.error('Auto update:',e.message));},mins*60*1000);
}
if (getenv('AUTO_TRAIN','false').toLowerCase()==='true') {
  const hours=Math.max(24,Number(getenv('TRAIN_EVERY_HOURS','168')));
  setInterval(()=>{if(!busy)perform('train').catch(e=>console.error('Auto train:',e.message));},hours*60*60*1000);
}

}
module.exports={perform,status,startSchedule};
