"""Recuperación de registros del corpus para cada turno.

Dos implementaciones con la misma interfaz:
- RecuperadorLocal: TF-IDF sobre el TSV v2, sin servidor. Sirve para el lanzamiento con
  650 registros y para pruebas; no entiende sinónimos ("rencor" no encuentra "ira").
- RecuperadorQdrant: BGE-M3 híbrido (denso + disperso) sobre la colección ingerida.
  Entiende el sentido y cruza idiomas. Requiere qdrant-client y FlagEmbedding.

Qué devuelve: registros completos en el idioma del usuario (fuente, reflexión, ejercicio,
contexto, metadatos de cita) y, si el registro tiene 'par', también el registro par.
Prioridad al tema detectado (amor, trabajo, perdon, empatia, el_otro) sin excluir otros.
"""
from __future__ import annotations

import pandas as pd

from . import config

CAMPOS_REGISTRO = ["registro_id", "modalidad", "tradicion", "tema", "capitulo", "obra", "licencia", "par",
                   "contexto", "estado"]
BONO_TEMA = 0.15


def cargar_registros(ruta=config.CORPUS_V2, estados=None) -> pd.DataFrame:
    """v2 (1 fila = 1 documento) -> 1 fila por registro y por idioma, con fuente/contemporaneo/ejercicio."""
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
               tema: str | None = None, n_tradiciones: int = 2, excluir: set[str] | None = None) -> list[dict]:
        """Un registro por tradición. Si no hay tradiciones elegidas, las n mejor puntuadas."""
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
    def __init__(self, ruta=config.CORPUS_V2, estados=None):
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


class RecuperadorQdrant(RecuperadorBase):
    """Búsqueda híbrida en Qdrant. Necesita el corpus ingerido con ingestar_qdrant.py."""

    def __init__(self, ruta=config.CORPUS_V2, estados=None):
        from qdrant_client import QdrantClient
        from FlagEmbedding import BGEM3FlagModel

        # Los textos completos se leen del TSV (mismos estados); Qdrant solo puntúa.
        self.registros = cargar_registros(ruta, estados).reset_index(drop=True)
        self.cliente = QdrantClient(url=config.QDRANT_URL)
        self.modelo = BGEM3FlagModel("BAAI/bge-m3", use_fp16=True)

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
    return RecuperadorQdrant() if tipo == "qdrant" else RecuperadorLocal()
