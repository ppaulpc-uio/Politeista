"""Recuperación de registros del corpus para cada turno.

Tres implementaciones con la misma interfaz:
- RecuperadorLocal: TF-IDF sobre el TSV v2, sin modelo. Solo para pruebas: no entiende
  sinónimos ni conjugaciones (38 % de acierto en la prueba adversarial del 1 dic. 2026).
- RecuperadorSemantico: BGE-M3 en memoria, sin Qdrant. Es el de producción (2 dic. 2026;
  orden por reflexión + cita desde el 10 dic.).
  Los vectores del corpus se calculan una vez (pipeline/vectorizar_corpus.py); en cada
  turno solo se vectoriza la pregunta.
- RecuperadorQdrant: BGE-M3 con Qdrant. Se conserva por si el corpus crece a decenas de
  miles de registros; con 650 no hace falta un servidor de vectores.

Qué devuelve: registros completos en el idioma del usuario (fuente, reflexión, ejercicio,
contexto, metadatos de cita) y, si el registro tiene 'par', también el registro par.
Prioridad al tema detectado (amor, trabajo, perdon, empatia, el_otro) sin excluir otros.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import config

CAMPOS_REGISTRO = ["registro_id", "modalidad", "tradicion", "tema", "capitulo", "obra", "licencia", "par",
                   "contexto", "estado"]
BONO_TEMA = 0.15
# Largo máximo de la pregunta para BGE-M3 (en unidades del modelo). Un mensaje largo de un
# usuario cabe de sobra; el modelo admite hasta 8192.
MAX_LARGO_PREGUNTA = 512


def cargar_registros(ruta=None, estados=None) -> pd.DataFrame:
    """v2 (1 fila = 1 documento) -> 1 fila por registro y por idioma, con fuente/contemporaneo/ejercicio."""
    # Valores leídos al llamar, no al importar: así un cambio de configuración (o una prueba) se respeta.
    ruta = ruta or config.CORPUS_V2
    estados = estados or config.ESTADOS
    v2 = pd.read_csv(ruta, sep="\t", dtype=str, keep_default_na=False)
    v2 = v2[v2["estado"].isin(estados)]
    if v2.empty:
        raise RuntimeError(f"El corpus no tiene documentos con estado {estados}")
    ancho = v2.pivot_table(index=CAMPOS_REGISTRO + ["idioma"], columns="tipo", values="texto",
                           aggfunc="first").reset_index()
    trad = v2.drop_duplicates(["registro_id", "idioma"]).set_index(["registro_id", "idioma"])["traductor_edicion"]
    ancho["traductor_edicion"] = [trad[(r, i)] for r, i in zip(ancho["registro_id"], ancho["idioma"])]
    for t in ["fuente", "contemporaneo", "ejercicio"]:
        if t not in ancho.columns:
            ancho[t] = ""
        ancho[t] = ancho[t].fillna("")
    ancho.columns.name = None
    return ancho


def a_dict(fila: pd.Series) -> dict:
    d = {
        "id": fila["registro_id"], "tradicion": fila["tradicion"], "tema": fila["tema"],
        "capitulo": fila["capitulo"], "obra": fila["obra"], "fuente": fila["fuente"],
        "traductor_edicion": fila["traductor_edicion"], "contemporaneo": fila["contemporaneo"],
        "licencia": fila["licencia"],
    }
    if fila["ejercicio"]:
        d["ejercicio"] = fila["ejercicio"]
    if fila["contexto"] != "sin_contexto":
        d["contexto"] = fila["contexto"]
    return d


class RecuperadorBase:
    registros: pd.DataFrame

    def _puntuar(self, consulta: str, idioma: str, candidatos: pd.DataFrame) -> pd.Series:
        raise NotImplementedError

    def buscar(self, consulta: str, idioma: str, modalidad: str, tradiciones: list[str] | None = None,
               tema: str | None = None, n_tradiciones: int = 2, excluir: set[str] | None = None,
               uso_tradiciones: dict[str, int] | None = None) -> list[dict]:
        """Un registro por tradición. Si no hay tradiciones elegidas, las n mejor puntuadas.

        uso_tradiciones (variedad, decidido por el autor el 10 dic. 2026): cuántas veces recibió
        esta persona cada tradición esta semana. Si Politeísta elige las tradiciones, van primero las
        menos usadas y, entre ellas, las mejor puntuadas: quien vuelve con el mismo problema escucha
        otras voces. Si la persona eligió sus tradiciones, se respeta su elección.
        """
        excluir = excluir or set()
        cand = self.registros[(self.registros["idioma"] == idioma) & (self.registros["modalidad"] == modalidad)
                              & ~self.registros["registro_id"].isin(excluir)]
        if tradiciones:
            cand = cand[cand["tradicion"].isin(tradiciones)]
        if cand.empty:
            return []
        puntos = self._puntuar(consulta, idioma, cand)
        if tema:
            puntos = puntos + BONO_TEMA * (cand["tema"] == tema).astype(float).values
        cand = cand.assign(_p=puntos).sort_values("_p", ascending=False)
        mejores = cand.drop_duplicates("tradicion")
        if tradiciones:
            orden = {t: i for i, t in enumerate(tradiciones)}
            mejores = mejores.sort_values("tradicion", key=lambda s: s.map(orden))
        else:
            if uso_tradiciones:
                uso = mejores["tradicion"].map(lambda t: uso_tradiciones.get(t, 0))
                mejores = mejores.assign(_uso=uso.values).sort_values(["_uso", "_p"], ascending=[True, False])
            mejores = mejores.head(n_tradiciones)
        salida = []
        for _, fila in mejores.iterrows():
            d = a_dict(fila)
            if fila["par"] != "sin_par":
                par = self.registros[(self.registros["registro_id"] == fila["par"]) &
                                     (self.registros["idioma"] == idioma)]
                if not par.empty:
                    d["par"] = a_dict(par.iloc[0])
            salida.append(d)
        return salida


class RecuperadorLocal(RecuperadorBase):
    def __init__(self, ruta=None, estados=None):
        from sklearn.feature_extraction.text import TfidfVectorizer

        self.registros = cargar_registros(ruta, estados).reset_index(drop=True)
        self.vectorizadores, self.matrices = {}, {}
        for idi, grupo in self.registros.groupby("idioma"):
            texto = (grupo["fuente"] + " " + grupo["contemporaneo"] + " " + grupo["tema"].str.replace("_", " "))
            vec = TfidfVectorizer(strip_accents="unicode", lowercase=True, ngram_range=(1, 2),
                                  sublinear_tf=True, min_df=1)
            self.vectorizadores[idi] = vec
            self.matrices[idi] = (vec.fit_transform(texto), grupo.index.to_numpy())

    def _puntuar(self, consulta, idioma, candidatos):
        from sklearn.metrics.pairwise import linear_kernel

        mat, indices = self.matrices[idioma]
        q = self.vectorizadores[idioma].transform([consulta])
        sim = linear_kernel(q, mat).ravel()
        mapa = dict(zip(indices, sim))
        return pd.Series([mapa[i] for i in candidatos.index], index=candidatos.index).values


# --- BGE-M3 -----------------------------------------------------------------

def cargar_bge_m3():
    """Carga BGE-M3 (unos 2,3 GB de RAM). En CPU se usa fp32: fp16 no acelera y puede fallar."""
    from FlagEmbedding import BGEM3FlagModel

    return BGEM3FlagModel("BAAI/bge-m3", use_fp16=False)


def puntaje_disperso(pregunta: dict, documento: dict) -> float:
    """Coincidencia léxica de BGE-M3: suma de pesos de las palabras que comparten."""
    if len(pregunta) > len(documento):
        pregunta, documento = documento, pregunta
    return sum(peso * documento[tok] for tok, peso in pregunta.items() if tok in documento)


def guardar_vectores(ruta: Path, doc_ids, hashes, densos: np.ndarray, dispersos: list[dict]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        ruta,
        doc_id=np.array(doc_ids, dtype=str),
        texto_hash=np.array(hashes, dtype=str),
        densos=np.asarray(densos, dtype=np.float16),   # la mitad de memoria; la precisión sobra
        dispersos=np.array([json.dumps(d) for d in dispersos], dtype=str),
    )


def leer_vectores(ruta: Path) -> dict:
    with np.load(ruta, allow_pickle=False) as z:
        return {
            "doc_id": z["doc_id"].tolist(),
            "texto_hash": z["texto_hash"].tolist(),
            "densos": z["densos"],
            "dispersos": [json.loads(s) for s in z["dispersos"]],
        }


class RecuperadorSemantico(RecuperadorBase):
    """BGE-M3 en memoria: sentido (vector denso) + palabras compartidas (pesos dispersos).

    Por qué así:
    - Con 650 registros (4.350 documentos), comparar la pregunta con todos los vectores es
      una multiplicación de matrices de milisegundos. Qdrant sería otro servicio que vigilar
      y otro gasto de RAM sin ganar calidad.
    - Se compara con los documentos de los tres idiomas, no solo con el del usuario: BGE-M3
      pone en el mismo espacio el mismo sentido en distintos idiomas, y así una pregunta
      mezclada («nao quero vivir») o con ortografía antigua sigue encontrando el registro.
      Lo que se entrega es siempre la versión del idioma del usuario.
    - Cada registro vale lo que su mejor documento (la fuente, la reflexión o el ejercicio).
    - Si el corpus cambió y los vectores no, se niega a arrancar: un buscador desfasado
      respondería con pasajes equivocados sin dar ningún error visible.
    """

    def __init__(self, ruta=None, estados=None, ruta_vectores=None, modelo=None,
                 peso_disperso: float | None = None, peso_reflexion: float | None = None):
        # 10 dic. 2026: antes los valores por defecto se fijaban al importar el módulo (así funciona
        # Python), y un cambio posterior de config.VECTORES no se respetaba. Ahora se leen aquí.
        ruta = ruta or config.CORPUS_V2
        ruta_vectores = ruta_vectores or config.VECTORES
        peso_disperso = config.PESO_DISPERSO if peso_disperso is None else peso_disperso
        peso_reflexion = config.PESO_REFLEXION if peso_reflexion is None else peso_reflexion
        self.registros = cargar_registros(ruta, estados).reset_index(drop=True)
        v2 = pd.read_csv(ruta, sep="\t", dtype=str, keep_default_na=False)
        v2 = v2[v2["estado"].isin(estados or config.ESTADOS)]

        ruta_vectores = Path(ruta_vectores)
        if not ruta_vectores.exists():
            raise FileNotFoundError(
                f"No están los vectores del corpus ({ruta_vectores}). "
                "Calcúlalos con: python pipeline/vectorizar_corpus.py")
        vec = leer_vectores(ruta_vectores)
        pos = {d: i for i, d in enumerate(vec["doc_id"])}
        faltan = [d for d in v2["doc_id"] if d not in pos]
        cambiados = [d for d, h in zip(v2["doc_id"], v2["texto_hash"]) if d in pos and vec["texto_hash"][pos[d]] != h]
        if faltan or cambiados:
            ejemplos = ", ".join((faltan + cambiados)[:3])
            raise RuntimeError(
                f"Los vectores no corresponden al corpus: {len(faltan)} documentos sin vector y "
                f"{len(cambiados)} con texto cambiado (p. ej. {ejemplos}). "
                "Vuelve a correr: python pipeline/vectorizar_corpus.py")

        filas = [pos[d] for d in v2["doc_id"]]
        self.doc_registro = v2["registro_id"].to_numpy()
        self.densos = vec["densos"][filas].astype(np.float32)
        self.dispersos = [vec["dispersos"][i] for i in filas]
        self.peso_disperso = peso_disperso
        self.peso_reflexion = peso_reflexion
        # Pares (registro, idioma) con su cita y su reflexión (10 dic. 2026). El ejercicio no se usa
        # para buscar: los ejercicios comparten plantilla y se parecían a cualquier pregunta.
        docs = v2.reset_index(drop=True)
        clave = docs["registro_id"] + "|" + docs["idioma"]
        fuente = {k: i for i, (k, t) in enumerate(zip(clave, docs["tipo"])) if t == "fuente"}
        reflexion = {k: i for i, (k, t) in enumerate(zip(clave, docs["tipo"])) if t == "contemporaneo"}
        pares = [k for k in fuente if k in reflexion]
        self.par_fuente = np.array([fuente[k] for k in pares])
        self.par_reflexion = np.array([reflexion[k] for k in pares])
        self.par_registro = np.array([k.split("|")[0] for k in pares])
        self.modelo = modelo if modelo is not None else cargar_bge_m3()

    def puntajes_por_registro(self, consulta: str) -> pd.Series:
        emb = self.modelo.encode([consulta], return_dense=True, return_sparse=True, max_length=MAX_LARGO_PREGUNTA)
        q_denso = np.asarray(emb["dense_vecs"][0], dtype=np.float32)
        q_disperso = {str(k): float(v) for k, v in emb["lexical_weights"][0].items()}
        denso = self.densos @ q_denso
        disperso = np.array([puntaje_disperso(q_disperso, d) for d in self.dispersos], dtype=np.float32)
        total = denso + self.peso_disperso * disperso
        # 10 dic. 2026: antes, cada registro valía su MEJOR documento (cita, reflexión o ejercicio,
        # en 3 idiomas). Ganaban por casualidad los textos muy cortos y los ejercicios genéricos
        # («hubness»): la aceituna de Marco Aurelio salía en 3 de 6 meditaciones. Ahora, en cada
        # idioma, se combinan reflexión (60 %, lenguaje de hoy, como escribe la gente) y cita (40 %),
        # y el registro vale su mejor idioma. Prueba adversarial: 38 % -> 49 %; preguntas nuevas
        # (no usadas para ajustar): 54 % -> 62,5 %.
        w = self.peso_reflexion
        par = w * total[self.par_reflexion] + (1 - w) * total[self.par_fuente]
        return pd.Series(par).groupby(self.par_registro).max()

    def _puntuar(self, consulta, idioma, candidatos):
        mejor = self.puntajes_por_registro(consulta)
        return candidatos["registro_id"].map(mejor).fillna(0.0).to_numpy()


class RecuperadorQdrant(RecuperadorBase):
    """Búsqueda híbrida en Qdrant. Necesita el corpus ingerido con ingestar_qdrant.py."""

    def __init__(self, ruta=None, estados=None):
        from qdrant_client import QdrantClient

        # Los textos completos se leen del TSV (mismos estados); Qdrant solo puntúa.
        self.registros = cargar_registros(ruta, estados).reset_index(drop=True)
        self.cliente = QdrantClient(url=config.QDRANT_URL)
        self.modelo = cargar_bge_m3()

    def _puntuar(self, consulta, idioma, candidatos):
        from qdrant_client import models

        emb = self.modelo.encode([consulta], return_dense=True, return_sparse=True)
        disperso = emb["lexical_weights"][0]
        filtro = models.Filter(must=[
            models.FieldCondition(key="idioma", match=models.MatchValue(value=idioma)),
            models.FieldCondition(key="registro_id", match=models.MatchAny(any=candidatos["registro_id"].tolist())),
        ])
        res = self.cliente.query_points(
            config.QDRANT_COLECCION,
            prefetch=[
                models.Prefetch(query=emb["dense_vecs"][0].tolist(), using="denso", filter=filtro, limit=200),
                models.Prefetch(query=models.SparseVector(indices=[int(k) for k in disperso],
                                                          values=[float(v) for v in disperso.values()]),
                                using="disperso", filter=filtro, limit=200),
            ],
            query=models.FusionQuery(fusion=models.Fusion.RRF), limit=400, with_payload=["registro_id"],
        ).points
        mejor = {}
        for p in res:   # varios documentos por registro: vale el mejor
            rid = p.payload["registro_id"]
            mejor[rid] = max(mejor.get(rid, 0.0), p.score)
        return candidatos["registro_id"].map(lambda r: mejor.get(r, 0.0)).values


def crear_recuperador(tipo: str = config.RECUPERADOR) -> RecuperadorBase:
    """Sin plan B silencioso: si se pide 'semantico' y faltan los vectores, falla al arrancar.
    Caer en TF-IDF sin avisar dejaría a los usuarios con un buscador malo sin que nadie lo note."""
    if tipo == "semantico":
        return RecuperadorSemantico()
    if tipo == "qdrant":
        return RecuperadorQdrant()
    return RecuperadorLocal()
