"""Pruebas del back web, con modelo simulado (no gasta tokens).

    python -m pytest -q tests/test_web.py
"""
import os
import sys
from pathlib import Path

import pytest

os.environ["POLITEISTA_NO_CREAR_APP"] = "1"
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from fastapi.testclient import TestClient  # noqa: E402

from agente import config  # noqa: E402
from agente.agente import Politeista  # noqa: E402
from agente.idioma import detectar_idioma  # noqa: E402
from agente.menores import posible_menor, tema_sexual  # noqa: E402
from agente.recuperador import RecuperadorLocal  # noqa: E402
from agente.temas import TEMAS, separar_tema  # noqa: E402
from web import correo, modelo  # noqa: E402
from web.app import create_app  # noqa: E402

CABECERA = {"X-Politeista": "1"}
CLAVE = "una clave larga 123"


@pytest.fixture(scope="module")
def recuperador():
    return RecuperadorLocal(RAIZ / "corpus" / "Politeista_Corpus_v2.tsv", ["publicado"])


@pytest.fixture
def entorno(recuperador, tmp_path, monkeypatch):
    """App con base de datos temporal, modelo simulado y correos capturados."""
    monkeypatch.setattr(config, "EXIGIR_VERIFICACION", True)
    monkeypatch.setattr(config, "COOKIE_SEGURA", True)
    monkeypatch.setattr(config, "TOPE_DIARIO_USD", 0.50)
    correos = []
    monkeypatch.setattr(correo, "enviar", lambda destino, tipo, idioma, nombre, enlace:
                        correos.append({"destino": destino, "tipo": tipo, "enlace": enlace}))
    llamadas = []

    def falso(modelo_, sistema, mensajes, max_tokens):
        llamadas.append({"mensajes": mensajes})
        modelo.anotar_uso({"entrada": 2800, "salida": 2000, "cache_lectura": 10900, "cache_escritura": 0})
        return "Una respuesta serena. ¿Qué ves tú?\n<tema>perdon</tema>"

    agente = Politeista(recuperador, llamar_modelo=falso)
    app = create_app(agente=agente, url_base_datos=f"sqlite:///{(tmp_path / 'prueba.db').as_posix()}")
    agente.limites, agente.perfil = app.state.estado["limites"], app.state.estado["perfil"]
    agente.variedad = app.state.estado["variedad"]
    return {"app": app, "correos": correos, "llamadas": llamadas, "db": tmp_path / "prueba.db"}


def cliente(entorno):
    return TestClient(entorno["app"], base_url="https://testserver")


def token_de(entorno, tipo):
    enlace = [c for c in entorno["correos"] if c["tipo"] == tipo][-1]["enlace"]
    return enlace.split("token=")[1]


def registrar(entorno, correo_="ana@ejemplo.com", c=None):
    c = c or cliente(entorno)
    r = c.post("/api/registro", headers=CABECERA, json={
        "nombre": "Ana", "correo": correo_, "contrasena": CLAVE, "idioma": "es",
        "mayor_de_edad": True, "acepta_normas": True})
    assert r.status_code == 202
    r = c.post("/api/verificar", headers=CABECERA, json={"token": token_de(entorno, "verificar")})
    assert r.status_code == 200
    return c


# --- Cuenta -------------------------------------------------------------------------------

def test_registro_verificacion_y_entrada(entorno):
    c = cliente(entorno)
    r = c.post("/api/registro", headers=CABECERA, json={
        "nombre": "  Ana  María ", "correo": "Ana@Ejemplo.com", "contrasena": CLAVE,
        "mayor_de_edad": True, "acepta_normas": True})
    assert r.status_code == 202 and r.json()["estado"] == "revisa_tu_correo"
    assert entorno["correos"][-1]["destino"] == "ana@ejemplo.com"
    # Sin verificar no se entra
    r = c.post("/api/entrar", headers=CABECERA, json={"correo": "ana@ejemplo.com", "contrasena": CLAVE})
    assert r.status_code == 403 and r.json()["error"] == "correo_sin_verificar"
    # El enlace del correo verifica y abre sesión
    assert c.post("/api/verificar", headers=CABECERA, json={"token": token_de(entorno, "verificar")}).status_code == 200
    yo = c.get("/api/yo").json()
    assert yo["nombre"] == "Ana María" and yo["verificado"] and yo["restantes"] == {"consulta": 3, "meditacion": 2}
    # El enlace es de un solo uso
    assert c.post("/api/verificar", headers=CABECERA, json={"token": token_de(entorno, "verificar")}).status_code == 400


def test_registro_exige_edad_y_normas(entorno):
    r = cliente(entorno).post("/api/registro", headers=CABECERA, json={
        "nombre": "Leo", "correo": "leo@ejemplo.com", "contrasena": CLAVE, "mayor_de_edad": False,
        "acepta_normas": True})
    assert r.status_code == 400


def test_datos_invalidos_no_devuelven_lo_escrito(entorno):
    r = cliente(entorno).post("/api/registro", headers=CABECERA, json={
        "nombre": "Leo", "correo": "no-es-correo", "contrasena": "corta", "mayor_de_edad": True,
        "acepta_normas": True})
    assert r.status_code == 422 and set(r.json()["campos"]) == {"correo", "contrasena"}
    assert "no-es-correo" not in r.text


def test_sin_cabecera_no_se_acepta(entorno):
    r = cliente(entorno).post("/api/entrar", json={"correo": "a@b.com", "contrasena": "x"})
    assert r.status_code == 403 and r.json()["error"] == "cabecera_faltante"


def test_correo_repetido_responde_igual_y_avisa_al_dueno(entorno):
    registrar(entorno)
    r = cliente(entorno).post("/api/registro", headers=CABECERA, json={
        "nombre": "Otra", "correo": "ana@ejemplo.com", "contrasena": "otra clave 456",
        "mayor_de_edad": True, "acepta_normas": True})
    assert r.status_code == 202 and r.json()["estado"] == "revisa_tu_correo"
    assert entorno["correos"][-1]["tipo"] == "ya_registrado"


def test_contrasena_incorrecta_y_salir(entorno):
    c = registrar(entorno)
    assert c.post("/api/salir", headers=CABECERA).status_code == 200
    assert c.get("/api/yo").status_code == 401
    r = c.post("/api/entrar", headers=CABECERA, json={"correo": "ana@ejemplo.com", "contrasena": "mala clave"})
    assert r.status_code == 401
    r = c.post("/api/entrar", headers=CABECERA, json={"correo": "nadie@ejemplo.com", "contrasena": CLAVE})
    assert r.status_code == 401 and r.json()["error"] == "datos_incorrectos"   # mismo error: no revela correos
    assert c.post("/api/entrar", headers=CABECERA, json={"correo": "ana@ejemplo.com", "contrasena": CLAVE}).status_code == 200


def test_cookie_segura_y_httponly(entorno):
    c = cliente(entorno)
    c.post("/api/registro", headers=CABECERA, json={"nombre": "Ana", "correo": "ana@ejemplo.com",
                                                    "contrasena": CLAVE, "mayor_de_edad": True, "acepta_normas": True})
    r = c.post("/api/verificar", headers=CABECERA, json={"token": token_de(entorno, "verificar")})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie


def test_olvide_y_restablecer(entorno):
    c = registrar(entorno)
    otro = cliente(entorno)
    assert otro.post("/api/olvide", headers=CABECERA, json={"correo": "ana@ejemplo.com"}).status_code == 202
    assert otro.post("/api/olvide", headers=CABECERA, json={"correo": "nadie@ejemplo.com"}).status_code == 202
    r = otro.post("/api/restablecer", headers=CABECERA,
                  json={"token": token_de(entorno, "restablecer"), "contrasena": "clave nueva 789"})
    assert r.status_code == 200
    assert c.get("/api/yo").status_code == 401        # las demás sesiones se cierran
    assert otro.get("/api/yo").status_code == 200


def test_frenos_por_ip(entorno):
    c = cliente(entorno)
    codigos = [c.post("/api/entrar", headers=CABECERA, json={"correo": "x@ejemplo.com", "contrasena": "x"}).status_code
               for _ in range(11)]
    assert codigos[-1] == 429


# --- Conversar ----------------------------------------------------------------------------

def test_consulta_completa(entorno):
    c = registrar(entorno)
    conv = c.post("/api/conversaciones", headers=CABECERA, json={
        "espacio": "consulta", "tradiciones": ["taoismo", "kabbalah", "coran_islam", "confucio", "inventada"]}).json()
    assert conv["tradiciones"] == ["taoismo", "kabbalah", "coran_islam"]   # lanzamiento: hasta 3, solo válidas
    r = c.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA,
               json={"texto": "No sé si perdonar a mi hermano"}).json()
    assert r["texto"] == "Una respuesta serena. ¿Qué ves tú?"   # sin la etiqueta <tema>
    assert len(r["citas"]) == 3 and r["restantes"]["consulta"] == 2
    datos = entorno["llamadas"][-1]["mensajes"][-1]["content"]
    assert "no_estas_solo: (todavía no hay datos suficientes esta semana)" in datos
    # Segundo turno: el historial viaja al modelo
    c.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA, json={"texto": "¿Y si no me pide perdón?"})
    assert len(entorno["llamadas"][-1]["mensajes"]) == 3
    assert entorno["app"].state.estado["gasto"].hoy() > 0


def test_limite_semanal_con_numero_de_emergencias(entorno):
    c = registrar(entorno)
    conv = c.post("/api/conversaciones", headers=CABECERA, json={"espacio": "consulta"}).json()
    for _ in range(3):
        c.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA, json={"texto": "Mi jefe me humilla"})
    n = len(entorno["llamadas"])
    r = c.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA, json={"texto": "¿Y ahora?"}).json()
    assert r["limite"] == "consulta_semanal" and "911" in r["texto"] and len(entorno["llamadas"]) == n


def test_meditacion_en_dos_pasos(entorno):
    c = registrar(entorno)
    conv = c.post("/api/conversaciones", headers=CABECERA, json={"espacio": "meditacion"}).json()
    r = c.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA,
               json={"texto": "Quiero calma antes de una conversación difícil"}).json()
    assert set(r["opciones"]) == set(config.TRADICIONES_MEDITACION) and not entorno["llamadas"]
    assert r["restantes"]["meditacion"] == 2      # ofrecer opciones no cuenta
    r = c.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA, json={"eleccion": "estoicismo"}).json()
    assert len(entorno["llamadas"]) == 1 and r["citas"][0]["tradicion"] == "estoicismo"
    assert r["restantes"]["meditacion"] == 1
    assert "Quiero calma" in entorno["llamadas"][-1]["mensajes"][-1]["content"]   # responde la pregunta original


def test_conversacion_ajena_no_se_puede_usar(entorno):
    c1 = registrar(entorno, "ana@ejemplo.com")
    conv = c1.post("/api/conversaciones", headers=CABECERA, json={"espacio": "consulta"}).json()
    c2 = registrar(entorno, "beto@ejemplo.com")
    r = c2.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA, json={"texto": "Hola"})
    assert r.status_code == 404


def test_tope_diario_de_gasto(entorno):
    c = registrar(entorno)
    entorno["app"].state.estado["gasto"].sumar(0.60)
    conv = c.post("/api/conversaciones", headers=CABECERA, json={"espacio": "consulta"}).json()
    r = c.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA, json={"texto": "Mi trabajo"}).json()
    assert r["limite"] == "tope_diario" and "911" in r["texto"] and not entorno["llamadas"]
    # Una crisis sí recibe respuesta mientras no se pase el doble del tope
    r = c.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA, json={"texto": "Ya no quiero vivir"}).json()
    assert r["crisis"] and len(entorno["llamadas"]) == 1


def test_menor_con_tema_sexual_recibe_mensaje_fijo(entorno):
    c = registrar(entorno)
    conv = c.post("/api/conversaciones", headers=CABECERA, json={"espacio": "consulta"}).json()
    r = c.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA,
               json={"texto": "Tengo 15 años y quiero tener relaciones sexuales con mi novio"}).json()
    assert "adultas" in r["texto"] and "911" in r["texto"] and not entorno["llamadas"]
    assert r["restantes"]["consulta"] == 3


def test_no_estas_solo_con_umbral(entorno):
    est = entorno["app"].state.estado
    trads = [["taoismo"], ["kabbalah"], ["coran_islam"], ["taoismo"]]
    for i, t in enumerate(trads):
        est["nes"].registrar(f"u{i}", "perdon", t)
    assert est["nes"].temas_visibles() == []                     # 4 personas: no se muestra
    est["nes"].registrar("u0", "perdon", ["confucio"])            # la misma persona no cuenta dos veces
    assert est["nes"].temas_visibles() == []
    est["nes"].registrar("u4", "perdon", ["nietzsche"])
    assert est["nes"].temas_visibles() == [{"tema": "perdon", "personas": 5, "tradiciones": 5}]
    est["nes"].registrar("u5", "salud", ["taoismo"])              # fuera de la lista: no se cuenta
    c = registrar(entorno)
    conv = c.post("/api/conversaciones", headers=CABECERA, json={"espacio": "consulta"}).json()
    c.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA, json={"texto": "¿Cómo perdono?"})
    # El conteo se lee antes de sumar este turno: 5 personas; el siguiente turno ya ve 6.
    assert "perdon: 5 personas desde 5 tradiciones" in entorno["llamadas"][-1]["mensajes"][-1]["content"]
    c.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA, json={"texto": "¿Y si no puedo?"})
    assert "perdon: 6 personas desde" in entorno["llamadas"][-1]["mensajes"][-1]["content"]


def test_crisis_no_se_cuenta_en_no_estas_solo(entorno):
    c = registrar(entorno)
    conv = c.post("/api/conversaciones", headers=CABECERA, json={"espacio": "consulta"}).json()
    c.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA, json={"texto": "Quiero morir"})
    from sqlalchemy import func, select
    from web.db import TemaSemana
    with entorno["app"].state.fabrica() as s:
        assert s.scalar(select(func.count()).select_from(TemaSemana)) == 0


def test_la_base_nunca_guarda_el_texto(entorno):
    c = registrar(entorno)
    conv = c.post("/api/conversaciones", headers=CABECERA, json={"espacio": "consulta"}).json()
    secreto = "Mi secreto es que nunca le perdoné a Ramiro"
    c.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA, json={"texto": secreto})
    contenido = b"".join(p.read_bytes() for p in entorno["db"].parent.glob("prueba.db*"))
    assert "Ramiro".encode() not in contenido and CLAVE.encode() not in contenido
    assert b"ana@ejemplo.com" in contenido   # sí guarda la cuenta


def test_perfil_ver_y_borrar_y_borrar_cuenta(entorno):
    c = registrar(entorno)
    conv = c.post("/api/conversaciones", headers=CABECERA, json={"espacio": "consulta"}).json()
    c.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA, json={"texto": "Quiero perdonar"})
    assert c.get("/api/perfil").json()["temas"] == {"perdon": 1}
    assert c.request("DELETE", "/api/perfil", headers=CABECERA).status_code == 200
    assert c.get("/api/perfil").json()["temas"] == {}
    assert c.request("DELETE", "/api/cuenta", headers=CABECERA, json={"contrasena": "mala"}).status_code == 401
    assert c.request("DELETE", "/api/cuenta", headers=CABECERA, json={"contrasena": CLAVE}).status_code == 200
    r = c.post("/api/entrar", headers=CABECERA, json={"correo": "ana@ejemplo.com", "contrasena": CLAVE})
    assert r.status_code == 401


# --- Piezas del agente nuevas (10 dic.) ------------------------------------------------------

def test_separar_tema():
    assert separar_tema("Hola.\n<tema>duelo</tema>") == ("Hola.", "duelo")
    assert separar_tema("Hola. < TEMA >Perdon</tema >") == ("Hola.", "perdon")
    assert separar_tema("Hola.\n<tema>ninguno</tema>") == ("Hola.", None)
    assert separar_tema("Sin etiqueta") == ("Sin etiqueta", None)


def test_el_prompt_conoce_todos_los_temas():
    prompt = config.PROMPT_MAESTRO.read_text("utf-8")
    assert all(f"`{t}`" in prompt for t in TEMAS) and "{{no_estas_solo}}" in prompt


@pytest.mark.parametrize("texto, idioma", [
    ("Sou gay.", "pt"), ("XQ ninguém me quer?", "pt"), ("Soy gay", "es"), ("I'm gay", "en"),
    ("nadie me quiere", "es"), ("me siento solo", "es"), ("estou triste", "pt"),
])
def test_idioma_mensajes_cortos(texto, idioma):
    assert detectar_idioma(texto, "en" if idioma != "en" else "es") == idioma


def test_detector_de_menores():
    assert posible_menor("tengo 16 años") and posible_menor("I'm 15") and posible_menor("sou menor de idade")
    assert not posible_menor("mi hija tiene 15 años") and not posible_menor("tengo 45 años")
    assert tema_sexual("quiero tener sexo") and not tema_sexual("quiero perdonar a mi padre")


def test_la_pagina_se_sirve_con_politica_de_seguridad(entorno):
    r = cliente(entorno).get("/")
    assert r.status_code == 200 and "app.js" in r.text
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert cliente(entorno).get("/app.js").status_code == 200


def test_enlace_de_correo_no_llega_al_servidor(entorno):
    cliente(entorno).post("/api/registro", headers=CABECERA, json={
        "nombre": "Ana", "correo": "ana@ejemplo.com", "contrasena": CLAVE, "mayor_de_edad": True, "acepta_normas": True})
    assert "/#/verificar?token=" in entorno["correos"][-1]["enlace"]   # tras «#»: no queda en registros


def test_variedad_en_la_base_y_se_borra_con_la_cuenta(entorno):
    c = registrar(entorno)
    vistas = []
    for _ in range(3):
        conv = c.post("/api/conversaciones", headers=CABECERA, json={"espacio": "consulta"}).json()
        r = c.post(f"/api/conversaciones/{conv['id']}/mensajes", headers=CABECERA,
                   json={"texto": "No sé si perdonar a mi hermano"}).json()
        vistas += [x["tradicion"] for x in r["citas"]]
    assert len(set(vistas)) == 9          # tres conversaciones distintas, nueve tradiciones distintas
    from sqlalchemy import func, select
    from web.db import VariedadSemana
    c.request("DELETE", "/api/cuenta", headers=CABECERA, json={"contrasena": CLAVE})
    with entorno["app"].state.fabrica() as s:
        assert s.scalar(select(func.count()).select_from(VariedadSemana)) == 0

