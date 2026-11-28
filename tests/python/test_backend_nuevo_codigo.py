import asyncio
import os
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from config import database
from models import auth
import app as app_module
from routers.admin import examenes as admin_examenes
from routers.admin import retos as admin_retos
from routers.estudiantes import examenes as estudiantes_examenes


# ---------------------------------------------------------------- database.py
class _ConexionFalsa:
    def __init__(self):
        self.cerrada = False

    def close(self):
        self.cerrada = True


def test_obtener_conexion_lee_credenciales_del_entorno(monkeypatch):
    monkeypatch.setenv("DB_PASSWORD", "clave-de-prueba")
    monkeypatch.setenv("DB_HOST", "db.local")
    capturado = {}
    conexion = _ConexionFalsa()

    def conectar_falso(**kwargs):
        capturado.update(kwargs)
        return conexion

    monkeypatch.setattr(database.psycopg2, "connect", conectar_falso)
    with database.obtener_conexion() as recibida:
        assert recibida is conexion
    assert capturado["password"] == "clave-de-prueba"
    assert capturado["host"] == "db.local"
    assert capturado["dbname"] == "lynko"
    assert conexion.cerrada


def test_obtener_conexion_propaga_el_error(monkeypatch):
    def conectar_roto(**kwargs):
        raise RuntimeError("sin conexión")

    monkeypatch.setattr(database.psycopg2, "connect", conectar_roto)
    with pytest.raises(RuntimeError):
        with database.obtener_conexion():
            pass


# ---------------------------------------------------------------- models/auth.py
class _SMTPFalso:
    instancias = []

    def __init__(self, host, port):
        self.host, self.port = host, port
        self.logins, self.envios = [], []
        _SMTPFalso.instancias.append(self)

    def starttls(self):
        self.tls = True

    def login(self, usuario, clave):
        self.logins.append((usuario, clave))

    def sendmail(self, remitente, destino, mensaje):
        self.envios.append((remitente, destino))

    def quit(self):
        self.cerrado = True


def test_enviar_correo_recuperacion_usa_las_credenciales_del_entorno(monkeypatch):
    monkeypatch.setenv("MAIL_USERNAME", "lynko@test.com")
    monkeypatch.setenv("MAIL_PASSWORD", "clave-app")
    monkeypatch.setenv("MAIL_SERVER", "smtp.test")
    monkeypatch.setenv("MAIL_PORT", "2525")
    _SMTPFalso.instancias.clear()
    monkeypatch.setattr(auth.smtplib, "SMTP", _SMTPFalso)

    assert auth.enviar_correo_recuperacion("alumno@test.com", "token-1") is True
    servidor = _SMTPFalso.instancias[0]
    assert (servidor.host, servidor.port) == ("smtp.test", 2525)
    assert servidor.logins == [("lynko@test.com", "clave-app")]
    assert servidor.envios == [("lynko@test.com", "alumno@test.com")]
    assert servidor.cerrado


def test_enviar_correo_recuperacion_devuelve_false_si_falla(monkeypatch):
    class _SMTPRechazado(_SMTPFalso):
        def login(self, usuario, clave):
            raise OSError("autenticación rechazada")

    monkeypatch.setattr(auth.smtplib, "SMTP", _SMTPRechazado)
    assert auth.enviar_correo_recuperacion("alumno@test.com", "token-2") is False


# ---------------------------------------------------------------- app.py (cookie)
def test_cookie_de_sesion_es_secure_por_defecto():
    assert app_module.COOKIE_SECURE is True


def _login_con_cookie(monkeypatch, secure):
    monkeypatch.setattr(app_module, "login_usuario", lambda correo, clave: (7, correo, "estudiante", "tok-abc"))
    monkeypatch.setattr(app_module, "COOKIE_SECURE", secure)
    respuesta = TestClient(app_module.app).post(
        "/login", data={"correo": "a@b.co", "contrasena": "x"}, follow_redirects=False
    )
    assert respuesta.status_code == 303
    return respuesta.headers["set-cookie"].lower()


def test_login_emite_cookie_secure(monkeypatch):
    assert "secure" in _login_con_cookie(monkeypatch, True)


def test_login_emite_cookie_sin_secure_si_se_configura(monkeypatch):
    assert "secure" not in _login_con_cookie(monkeypatch, False).replace("httponly", "")


# ---------------------------------------------------------------- routers/admin/examenes.py
@contextmanager
def _conexion_falsa():
    yield object()


def test_crear_pregunta_para_examen_guarda_la_pregunta_en_su_reto(monkeypatch):
    llamada = {}

    def insertar_falso(**kwargs):
        llamada.update(kwargs)
        return True, "ok"

    monkeypatch.setattr(admin_examenes, "obtener_conexion", _conexion_falsa)
    monkeypatch.setattr(admin_examenes, "insertar_pregunta_reto_db", insertar_falso)

    respuesta = asyncio.run(admin_examenes.crear_pregunta_para_examen(
        id_examen=4, pregunta="¿2+2?", opcion1="3", opcion2="4", opcion3="5",
        correcta="2", puntos_recompensa=10,
    ))
    assert llamada["id_reto"] == 4
    assert [o["es_correcta"] for o in llamada["opciones_list"]] == [False, True, False]
    assert respuesta.status_code == 303


# ---------------------------------------------------------------- routers/admin/retos.py
class _ArchivoFalso:
    filename = "audio final.mp3"

    def __init__(self, contenido):
        self._contenido = contenido

    async def read(self):
        return self._contenido


class _FormularioFalso(dict):
    pass


class _RequestFalso:
    def __init__(self, formulario):
        self._formulario = formulario

    async def form(self):
        return self._formulario


def test_crear_reto_guarda_el_audio_en_disco(monkeypatch, tmp_path):
    monkeypatch.setattr(admin_retos, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(admin_retos, "crear_nuevo_reto_completo_db", lambda *args: (True, "creado"))
    formulario = _FormularioFalso({
        "titulo": "Reto", "descripcion": "d", "puntos_recompensa_total": "50",
        "fecha_inicio": "2026-12-01T00:00:00", "fecha_fin": "2026-12-07T00:00:00",
        "link_audio": _ArchivoFalso(b"audio-bytes"),
    })

    respuesta = asyncio.run(admin_retos.crear_reto_con_audio_unico(_RequestFalso(formulario)))

    assert respuesta.status_code == 303
    guardados = os.listdir(tmp_path)
    assert len(guardados) == 1 and guardados[0].endswith("audio_final.mp3")
    with open(os.path.join(tmp_path, guardados[0]), "rb") as archivo:
        assert archivo.read() == b"audio-bytes"


# ---------------------------------------------------------------- routers/estudiantes/examenes.py
def test_resolver_examen_recibe_id_materia():
    parametros = estudiantes_examenes.vista_resolver_examen_individual.__code__.co_varnames
    assert "id_materia" in parametros[:4]


# ---------------------------------------------------------------- templates con el parcial compartido
@pytest.mark.parametrize("ruta", ["/login", "/registro"])
def test_formularios_de_acceso_incluyen_el_campo_de_contrasena(ruta):
    respuesta = TestClient(app_module.app).get(ruta)
    assert respuesta.status_code == 200
    assert 'id="inputPassword"' in respuesta.text
    assert 'type="email"' in respuesta.text
    assert '🙊' in respuesta.text
