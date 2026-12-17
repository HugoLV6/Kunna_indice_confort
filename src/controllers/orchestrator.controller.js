const service=require('../services/orchestrator.service');
function operation(name){return async(_req,res)=>{
  try{res.json(await service.perform(name));}
  catch(e){res.status(e.message.includes('en curso')?409:500).json({error:e.message});}
};}
function status(_req,res){res.json(service.status());}
module.exports={operation,status};
