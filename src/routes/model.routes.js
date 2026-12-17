const express = require('express');
const createController = require('../controllers/model.controller');
module.exports = role => {
    const router = express.Router();
    const controller = createController(role);
    router.get('/health', controller.health);
    router.get('/stats', controller.stats);
    router.get('/model', controller.model);
    if (role === 'predictor') {
        router.get('/dataset/example', controller.example);
        router.post('/predict', controller.predict);
    } else {
        router.post('/run', controller.run);
    }
    return router;
};
