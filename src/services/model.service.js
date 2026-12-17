const { spawn } = require('node:child_process');
const path = require('node:path');
const operations = new Set(['stats','model','run','example','predict']);
const worker = path.join(__dirname, '../../modelo/worker.py');

// Express recibe HTTP. Python solo ejecuta la lógica de datos y ML.
// Se pasa JSON por stdin, sin construir comandos con datos del usuario.
function execute(role, operation, payload = {}) {
    if (!operations.has(operation)) return Promise.reject(new Error('Operación no reconocida'));
    return new Promise((resolve, reject) => {
        const child = spawn(process.env.PYTHON_BIN || 'python', [worker, role, operation], {
            cwd: path.dirname(worker), stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true
        });
        let output = '';
        const timer = setTimeout(() => {
            child.kill('SIGKILL');
            const err = new Error('Tiempo máximo de ejecución superado'); err.status = 504;
            reject(err);
        }, 29 * 60 * 1000);
        child.stdout.setEncoding('utf8');
        child.stdout.on('data', chunk => { output += chunk; });
        child.stderr.on('data', chunk => process.stderr.write(chunk));
        child.stdin.on('error', () => {}); // el cierre prematuro se trata en close/error
        child.on('error', err => { clearTimeout(timer); reject(err); });
        child.on('close', code => {
            clearTimeout(timer);
            if (code !== 0) return reject(new Error('El proceso Python terminó con error'));
            try {
                const result = JSON.parse(output);
                if (!Number.isInteger(result.status) || !('data' in result)) throw new Error();
                resolve(result);
            } catch (_) { reject(new Error('Respuesta inválida del proceso Python')); }
        });
        child.stdin.end(JSON.stringify(payload));
    });
}
module.exports = { execute };
