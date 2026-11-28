const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { JSDOM } = require('jsdom');

const JS_DIR = path.join(__dirname, '..', '..', 'Lynko', 'Frontend', 'static', 'js');

// Crea un documento con el HTML indicado y la ventana de prueba.
function nuevoDocumento(html = '') {
    return new JSDOM(`<!doctype html><html><body>${html}</body></html>`, {
        url: 'http://localhost/',
        runScripts: 'outside-only',
    });
}

// Ejecuta un archivo real del frontend dentro de la ventana de prueba.
// Se usa file:// como nombre del script para que la cobertura V8 identifique el archivo.
function cargarScript(dom, nombre) {
    const archivo = path.join(JS_DIR, nombre);
    const codigo = fs.readFileSync(archivo, 'utf8');
    new vm.Script(codigo, { filename: 'file://' + archivo }).runInContext(dom.getInternalVMContext());
}

test('global.js: inicializa el temporizador compartido', () => {
    const dom = nuevoDocumento();
    cargarScript(dom, 'global.js');
    assert.equal(dom.window.temporizadorIntervalo, null);
    assert.equal(typeof dom.window.enviarPuntosMinijuego, 'function');
});

test('enviarPuntosMinijuego: envía los ids numéricos y devuelve ok cuando el servidor confirma', async () => {
    const dom = nuevoDocumento();
    cargarScript(dom, 'global.js');
    let cuerpoEnviado = null;
    dom.window.fetch = async (url, opciones) => {
        assert.equal(url, '/completar-minijuego');
        cuerpoEnviado = JSON.parse(opciones.body);
        return { ok: true, json: async () => ({ status: 'success' }) };
    };

    const resultado = await dom.window.enviarPuntosMinijuego('5', '9');

    assert.equal(resultado.ok, true);
    assert.deepEqual(JSON.parse(JSON.stringify(cuerpoEnviado)), { id_usuario: 5, actividad_id: 9, puntos: 40 });
});

test('enviarPuntosMinijuego: devuelve el mensaje del servidor cuando rechaza los puntos', async () => {
    const dom = nuevoDocumento();
    cargarScript(dom, 'global.js');
    dom.window.fetch = async () => ({ ok: false, json: async () => ({ status: 'error', mensaje: 'Sin cupo' }) });

    const resultado = await dom.window.enviarPuntosMinijuego(1, 2);

    assert.equal(resultado.ok, false);
    assert.equal(resultado.mensaje, 'Sin cupo');
});

test('memorama.js: iniciarContadorRegresivo guarda el intervalo y reemplaza el anterior', () => {
    const dom = nuevoDocumento('<span id="temporizador-3"></span>');
    cargarScript(dom, 'memorama.js');

    dom.window.iniciarContadorRegresivo(90, 3);
    const primero = dom.window.temporizadorIntervalo;
    assert.notEqual(primero, null);

    dom.window.iniciarContadorRegresivo(60, 3);
    assert.notEqual(dom.window.temporizadorIntervalo, primero);

    dom.window.clearInterval(dom.window.temporizadorIntervalo);
});

test('baile.js: la cámara arranca y el botón envía los puntos tras 16 aciertos', async () => {
    const dom = nuevoDocumento(`
        <video id="webcam-1"></video>
        <div id="feedbackIcono-1"></div>
        <button id="btn-completar-baile-1" style="display:none"></button>`);
    const alertas = [];
    dom.window.alert = (mensaje) => alertas.push(mensaje);
    let camaraCreada = null;
    let callbackResultados = null;
    dom.window.Pose = class {
        setOptions() {}
        onResults(callback) { callbackResultados = callback; }
        send() { return Promise.resolve(); }
    };
    dom.window.Camera = class {
        constructor(elemento, opciones) { this.opciones = opciones; camaraCreada = this; }
        start() { this.iniciada = true; }
    };
    const pedidos = [];
    dom.window.fetch = async (url, opciones) => {
        pedidos.push(JSON.parse(opciones.body));
        return { ok: false, json: async () => ({ status: 'error', mensaje: 'Intente de nuevo' }) };
    };

    cargarScript(dom, 'global.js');
    cargarScript(dom, 'baile.js');
    dom.window.iniciarMediaPipeBaile(1, 7, false);

    assert.equal(camaraCreada.iniciada, true);

    // Brazo arriba: muñeca (15) por encima del hombro (11)
    const landmarks = Array.from({ length: 33 }, () => ({ x: 0, y: 0.5 }));
    landmarks[15] = { x: 0, y: 0.1 };
    landmarks[11] = { x: 0, y: 0.4 };
    for (let i = 0; i < 16; i++) callbackResultados({ poseLandmarks: landmarks });

    dom.window.document.getElementById('btn-completar-baile-1').click();
    await new Promise((resolve) => setTimeout(resolve, 20));

    assert.deepEqual(JSON.parse(JSON.stringify(pedidos)), [{ id_usuario: 7, actividad_id: 1, puntos: 40 }]);
    assert.deepEqual(JSON.parse(JSON.stringify(alertas)), ['Intente de nuevo']);
});
