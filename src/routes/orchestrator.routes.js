const router=require('express').Router();
const controller=require('../controllers/orchestrator.controller');
for(const name of ['update','train','rebuild']) router.post(`/run/${name}`,controller.operation(name));
router.get('/status',controller.status);
module.exports=router;
