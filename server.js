// Punto de entrada común: Docker selecciona el servicio con SERVICE_ROLE.
const path = require('node:path');
require('dotenv').config({ path: path.join(__dirname, '.env') });
const { createApp, role, port } = require('./src/app');
const app = createApp(role);
const server = app.listen(port, '0.0.0.0', () => {
    console.log(`Kunna ${role} (Node.js + Express) listo en puerto ${port}`);
    if (role === 'orchestrator') require('./src/services/orchestrator.service').startSchedule();
});
// Dar tiempo a las operaciones largas, coordinadas por el orquestador.
server.requestTimeout = 36 * 60 * 1000;
