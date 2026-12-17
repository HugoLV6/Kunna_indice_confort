const service=require('../services/web.service');
function index(_req,res){res.render('index');}
async function status(_req,res){res.json(await service.status());}
async function predict(req,res){const r=await service.predict(req.body);res.status(r.status).json(r.data);}
async function example(_req,res){const r=await service.example();res.status(r.status).json(r.data);}
function operation(name){return async(_req,res)=>{const r=await service.operation(name);res.status(r.status).json(r.data);};}
module.exports={index,status,predict,example,operation};
