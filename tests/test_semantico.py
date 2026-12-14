"""Pruebas del recuperador semántico con un modelo simulado (no necesitan BGE-M3 ni el corpus real).

Qué comprueban: la mezcla de las dos señales, la búsqueda entre idiomas, que se devuelva el
idioma del usuario, la vectorización incremental y que no arranque con vectores desfasados.
La calidad real de BGE-M3 se mide aparte, con la prueba adversarial de 20 preguntas.
"""
import hashlib
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "pipeline"))

from agente.recuperador import RecuperadorSemantico, crear_recuperador, puntaje_disperso  # noqa: E402
from vectorizar_corpus import vectorizar  # noqa: E402

# Modelo simulado: cada palabra apunta a un "concepto"; el vector denso cuenta conceptos.
# Así "rencor" (es), "resentment" (en) y "ressentimento" (pt) quedan cerca, como en BGE-M3.
CONCEPTOS = {
    "rencor": 0, "ira": 0, "resentment": 0, "anger": 0, "ressentimento": 0, "raiva": 0,
    "perdonar": 1, "perdón": 1, "forgive": 1, "perdoar": 1, "perdão": 1,
    "trabajo": 2, "jefe": 2, "work": 2, "boss": 2, "trabalho": 2, "trabalhar": 2, "chefe": 2,
    "soledad": 3, "solo": 3, "nadie": 3, "lonely": 3, "alone": 3, "sozinho": 3, "ninguém": 3,
}


class ModeloFalso:
    def __init__(self):
        self.llamadas = 0

    def encode(self, textos, return_dense=True, return_sparse=True, **_):
        self.llamadas += len(textos)
        densos, dispersos = [], []
        for t in textos:
            palabras = [p.strip(".,;:¿?¡!«»").lower() for p in t.split()]
            v = np.zeros(8, dtype=np.float32)
            for p in palabras:
                if p in CONCEPTOS:
                    v[CONCEPTOS[p]] += 1
            v = v / (np.linalg.norm(v) or 1.0)
            densos.append(v)
            dispersos.append({str(abs(hash(p)) % 10_000): 0.1 for p in palabras if p})
        return {"dense_vecs": np.array(densos), "lexical_weights": dispersos}


REGISTROS = [
    # id, tradición, tema, fuente {es,en,pt}
    ("tao_perdon_001", "taoismo", "perdon",
     {"es": "Responde a la ira con perdón.", "en": "Answer anger with forgive.", "pt": "Responde à raiva com perdão."}),
    ("tao_trabajo_001", "taoismo", "trabajo",
     {"es": "El sabio hace su trabajo y se retira.", "en": "The sage does his work and withdraws.",
      "pt": "O sábio faz seu trabalho e se retira."}),
    ("conf_otro_001", "confucio", "el_otro",
     {"es": "Quien está solo busca al amigo.", "en": "Who is alone seeks a friend.",
      "pt": "Quem está sozinho busca o amigo."}),
    ("conf_trabajo_001", "confucio", "trabajo",
     {"es": "Sirve a tu jefe con lealtad.", "en": "Serve your boss with loyalty.",
      "pt": "Serve teu chefe com lealdade."}),
]


def escribir_corpus(ruta: Path, cambiar: str | None = None) -> Path:
    filas = []
    for rid, trad, tema, fuente in REGISTROS:
        for idi in ["es", "en", "pt"]:
            for tipo in ["fuente", "contemporaneo"]:
                texto = fuente[idi] if tipo == "fuente" else f"Reflexión {rid} {idi}"
                if cambiar and rid == cambiar and tipo == "fuente" and idi == "es":
                    texto += " (corregido)"
                filas.append({
                    "point_id": f"{rid}{tipo}{idi}", "doc_id": f"{rid}__{tipo}__{idi}", "registro_id": rid,
                    "modalidad": "ensenanza", "tradicion": trad, "tema": tema, "capitulo": "1", "idioma": idi,
                    "tipo": tipo, "texto": texto, "obra": "Obra", "traductor_edicion": f"Trad {idi}",
                    "licencia": "dominio_publico", "par": "sin_par", "contexto": "sin_contexto",
                    "estado": "publicado", "texto_hash": hashlib.sha256(texto.encode()).hexdigest()[:16],
                })
    pd.DataFrame(filas).to_csv(ruta, sep="\t", index=False)
    return ruta


@pytest.fixture
def entorno(tmp_path):
    corpus = escribir_corpus(tmp_path / "v2.tsv")
    vectores = tmp_path / "vec.npz"
    vectorizar(corpus, vectores, ["publicado"], modelo=ModeloFalso(), verbose=False)
    rec = RecuperadorSemantico(corpus, ["publicado"], vectores, modelo=ModeloFalso())
    return rec, corpus, vectores


def test_sinonimo_que_tfidf_no_encuentra(entorno):
    rec, _, _ = entorno
    # "rencor" no aparece en ningún texto; el sentido lleva a "ira"
    r = rec.buscar("Tengo mucho rencor", "es", "ensenanza", ["taoismo"])
    assert r[0]["id"] == "tao_perdon_001"


def test_conjugacion_y_otro_idioma(entorno):
    rec, _, _ = entorno
    # el fallo del 1 dic.: "trabalhar" no encontraba "trabalho"
    r = rec.buscar("Não consigo trabalhar", "pt", "ensenanza", ["confucio"])
    assert r[0]["id"] == "conf_trabajo_001"


def test_mensaje_mezclado_devuelve_idioma_del_usuario(entorno):
    rec, _, _ = entorno
    r = rec.buscar("ninguém me quiere, estoy solo", "es", "ensenanza", ["confucio"])
    assert r[0]["id"] == "conf_otro_001"
    assert r[0]["fuente"] == "Quien está solo busca al amigo."   # versión española
    assert r[0]["traductor_edicion"] == "Trad es"


def test_sin_tradicion_elegida_las_mejores(entorno):
    rec, _, _ = entorno
    r = rec.buscar("my boss at work", "en", "ensenanza", n_tradiciones=2)
    assert {x["tradicion"] for x in r} == {"taoismo", "confucio"}
    assert all(x["tema"] == "trabajo" for x in r)


def test_puntaje_disperso():
    assert puntaje_disperso({"1": 0.5, "2": 0.2}, {"1": 0.4, "3": 0.9}) == pytest.approx(0.2)
    assert puntaje_disperso({}, {"1": 1.0}) == 0


def test_vectorizacion_incremental(tmp_path):
    corpus = escribir_corpus(tmp_path / "v2.tsv")
    vectores = tmp_path / "vec.npz"
    m = ModeloFalso()
    assert vectorizar(corpus, vectores, ["publicado"], modelo=m, verbose=False)["vectorizados"] == 24
    escribir_corpus(corpus, cambiar="tao_trabajo_001")
    r = vectorizar(corpus, vectores, ["publicado"], modelo=m, verbose=False)
    assert r["vectorizados"] == 1 and m.llamadas == 25


def test_no_arranca_con_vectores_desfasados(entorno, tmp_path):
    _, corpus, vectores = entorno
    escribir_corpus(corpus, cambiar="conf_otro_001")
    with pytest.raises(RuntimeError, match="vectorizar_corpus"):
        RecuperadorSemantico(corpus, ["publicado"], vectores, modelo=ModeloFalso())


def test_no_arranca_sin_vectores(tmp_path):
    corpus = escribir_corpus(tmp_path / "v2.tsv")
    with pytest.raises(FileNotFoundError, match="vectorizar_corpus"):
        RecuperadorSemantico(corpus, ["publicado"], tmp_path / "no_existe.npz", modelo=ModeloFalso())


def test_crear_recuperador_semantico_sin_vectores_falla(monkeypatch, tmp_path):
    from agente import config
    monkeypatch.setattr(config, "VECTORES", tmp_path / "no_existe.npz")
    with pytest.raises(Exception):
        crear_recuperador("semantico")
