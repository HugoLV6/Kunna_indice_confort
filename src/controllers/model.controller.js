const service = require('../services/model.service');
function createController(role) {
    let busy = false;
    const handler = operation => async (req, res) => {
        if (operation === 'run' && busy) return res.status(409).json({detail:'Ya hay una operación en curso'});
        if (operation === 'run') busy = true;
        try {
            const result = await service.execute(role, operation, req.body ?? {});
            res.status(result.status).json(result.data);
        } catch (error) {
            console.error(error.message);
            res.status(error.status || 500).json({detail:error.message});
        } finally { if (operation === 'run') busy = false; }
    };
    return { health: (_req,res)=>res.json({servicio:role,estado:'ok'}),
        stats: handler('stats'), model: handler('model'), run: handler('run'),
        example: handler('example'), predict: handler('predict') };
}
module.exports = createController;
