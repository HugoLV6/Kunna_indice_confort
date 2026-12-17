const router=require('express').Router();
const controller=require('../controllers/web.controller');
router.get('/',controller.index);
router.get('/api/status',controller.status);
router.post('/api/predict',controller.predict);
router.get('/api/dataset/example',controller.example);
for(const name of ['update','train','rebuild']) router.post(`/api/${name}`,controller.operation(name));
module.exports=router;
