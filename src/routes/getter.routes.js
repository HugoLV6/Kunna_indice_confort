const router=require('express').Router();
const controller=require('../controllers/getter.controller');
router.get('/',controller.index);
router.get('/health',controller.health);
router.get('/stats',controller.stats);
router.post('/run',controller.run);
module.exports=router;
