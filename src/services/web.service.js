const ORCH=process.env.ORCHESTRATOR_URL || 'http://orquestador:3001';
const PRED=process.env.PREDICTOR_URL || 'http://predictor:8000';
const GET=process.env.GETTER_URL || 'http://getter:4001';
async function relay(base,uri,method='GET',body) {
  try {
    const r=await fetch(base+uri,{method,
      ...(method==='POST'?{headers:{'content-type':'application/json'},body:JSON.stringify(body||{})}:{}),
      signal:AbortSignal.timeout(35*60*1000)});
    const data=await r.json().catch(()=>({error:'Respuesta no JSON'}));
    return {status:r.status,data};
  } catch(e) {return {status:502,data:{error:`Servicio no disponible: ${e.message}`}};}
}
async function status(){
  const pull=async (base,route)=>{
    try{const r=await fetch(base+route,{signal:AbortSignal.timeout(5000)});return r.ok?await r.json():null;}
    catch{return null;}
  };
  const [model,db,orch]=await Promise.all([
    pull(PRED,'/model'),pull(GET,'/stats'),pull(ORCH,'/status')]);
  return {modelo:model,base_de_datos:db,orquestador:orch};
}
module.exports={status,predict:body=>relay(PRED,'/predict','POST',body),
  example:()=>relay(PRED,'/dataset/example'),
  operation:name=>relay(ORCH,`/run/${name}`,'POST',{})};
