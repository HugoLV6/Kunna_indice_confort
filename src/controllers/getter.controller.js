const service = require('../services/getter.service');
function index(_req,res){res.render('index');}
function health(_req,res){res.json({servicio:'getter',estado:'ok'});}
async function stats(_req,res){
  try {res.json(await service.stats());}
  catch(e){res.status(503).json({error:'MySQL no disponible'});}
}
async function run(_req,res){
  try {res.json(await service.run());}
  catch(e){res.status(e.status||500).json({error:e.message});}
}
module.exports={index,health,stats,run};
