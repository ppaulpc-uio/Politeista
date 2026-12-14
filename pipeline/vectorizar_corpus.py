"""Paso 3 del pipeline: calcula los vectores BGE-M3 del corpus v2, una sola vez.

Se corre en tu computadora (o en el servidor) cada vez que cambia el corpus. El agente
lee el archivo resultante y en cada turno solo vectoriza la pregunta del usuario.

Solo recalcula lo que cambió: si ya existe un archivo de vectores, reutiliza los
documentos cuyo texto_hash no cambió. La primera vez, con 4.350 documentos en CPU,
puede tardar entre 20 y 60 minutos; las siguientes, segundos.

Uso (desde la raíz del repositorio):
    python pipeline/vectorizar_corpus.py
    python pipeline/vectorizar_corpus.py --corpus corpus/Politeista_Corpus_v2.tsv --estados publicado
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from agente import config  # noqa: E402
from agente.recuperador import cargar_bge_m3, guardar_vectores, leer_vectores  # noqa: E402

# Los documentos del corpus son cortos; 1024 cubre de sobra el más largo (ejercicios incluidos)
# y gasta menos memoria que el máximo del modelo (8192).
MAX_LARGO_DOCUMENTO = 1024


def vectorizar(corpus: Path, salida: Path, estados: list[str], lote: int = 16, modelo=None,
               verbose: bool = True) -> dict:
    v2 = pd.read_csv(corpus, sep="\t", dtype=str, keep_default_na=False)
    v2 = v2[v2["estado"].isin(estados)].reset_index(drop=True)
    if v2.empty:
        raise RuntimeError(f"El corpus no tiene documentos con estado {estados}")

    previos = {}
    if salida.exists():
        ant = leer_vectores(salida)
        for i, (d, h) in enumerate(zip(ant["doc_id"], ant["texto_hash"])):
            previos[(d, h)] = (ant["densos"][i], ant["dispersos"][i])

    pendientes = [i for i, (d, h) in enumerate(zip(v2["doc_id"], v2["texto_hash"])) if (d, h) not in previos]
    if verbose:
        print(f"{len(v2)} documentos; {len(v2) - len(pendientes)} sin cambios; {len(pendientes)} por vectorizar")

    nuevos = {}
    if pendientes:
        modelo = modelo if modelo is not None else cargar_bge_m3()
        inicio = time.time()
        for k in range(0, len(pendientes), lote):
            idx = pendientes[k:k + lote]
            emb = modelo.encode(v2.loc[idx, "texto"].tolist(), batch_size=lote, max_length=MAX_LARGO_DOCUMENTO,
                                return_dense=True, return_sparse=True)
            for j, i in enumerate(idx):
                nuevos[i] = (np.asarray(emb["dense_vecs"][j]),
                             {str(t): float(p) for t, p in emb["lexical_weights"][j].items()})
            if verbose:
                hechos = min(k + lote, len(pendientes))
                print(f"  {hechos}/{len(pendientes)}  ({time.time() - inicio:.0f} s)", flush=True)

    densos, dispersos = [], []
    for i, (d, h) in enumerate(zip(v2["doc_id"], v2["texto_hash"])):
        den, dis = nuevos[i] if i in nuevos else previos[(d, h)]
        densos.append(den)
        dispersos.append(dis)
    guardar_vectores(salida, v2["doc_id"].tolist(), v2["texto_hash"].tolist(), np.vstack(densos), dispersos)
    if verbose:
        print(f"Vectores guardados en {salida}")
    return {"documentos": len(v2), "vectorizados": len(pendientes)}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--corpus", type=Path, default=config.CORPUS_V2)
    p.add_argument("--salida", type=Path, default=config.VECTORES)
    p.add_argument("--estados", default=",".join(config.ESTADOS))
    p.add_argument("--lote", type=int, default=16)
    a = p.parse_args()
    vectorizar(a.corpus, a.salida, [e.strip() for e in a.estados.split(",")], a.lote)
