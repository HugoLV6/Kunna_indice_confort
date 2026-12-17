const express = require('express');
const path = require('node:path');

const role = process.env.SERVICE_ROLE || 'web';
const ports = { web: 3000, getter: 4001, orchestrator: 3001,
    preprocessor: 8000, trainer: 8000, predictor: 8000 };
const port = Number(process.env.PORT || ports[role]);

// Como en Salud Electrónica: app registra las rutas, los controladores reciben
// las peticiones y los servicios contienen la lógica de negocio.
function createApp(serviceRole = role) {
    const app = express();
    app.use(express.json({limit: '16kb'}));
    switch (serviceRole) {
        case 'web':
        case 'getter':
            app.set('view engine', 'ejs');
            app.set('views', path.join(__dirname, '..', 'views', serviceRole));
            app.use('/', serviceRole === 'web' ? require('./routes/web.routes') : require('./routes/getter.routes'));
            break;
        case 'orchestrator':
            app.use('/', require('./routes/orchestrator.routes'));
            break;
        case 'predictor':
        case 'preprocessor':
        case 'trainer':
            app.use('/', require('./routes/model.routes')(serviceRole));
            break;
        default: throw new Error(`SERVICE_ROLE no reconocido: ${serviceRole}`);
    }
    app.use((_req, res) => res.status(404).json({detail: 'Ruta no disponible en este servicio'}));
    app.use((err, _req, res, next) => {
        if (res.headersSent) return next(err);
        res.status(err.status || 500).json({detail: err.status === 400 ? 'JSON no válido' : 'Error del servidor'});
    });
    return app;
}
module.exports = { createApp, role, port };
