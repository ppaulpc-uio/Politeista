"""Paso 4 del pipeline: vectoriza el corpus v2 y lo carga en Qdrant (búsqueda híbrida).

- Modelo: BGE-M3 (multilingüe: es/en/pt en el mismo espacio), vector denso + disperso.
  El denso capta el sentido ("me cuesta perdonar a mi hermano"); el disperso, palabras
  exactas ("Zaratustra", "Oxalá"). La búsqueda los combina.
- Solo entran los documentos con los estados pedidos (--estados). En producción: publicado.
- Antes de ingestar se pasa por validar_corpus: si falla, no se carga nada.
- point_id es determinista: un documento cuyo texto_hash no cambió no se vuelve a
  vectorizar (ahorra tiempo y dinero). Para cambiar el payload de puntos ya cargados
  (p. ej. añadir 'par' o 'contexto'), crea una colección nueva y mueve el alias.
- Payload: todos los metadatos. Se indexan los campos por los que se filtra
  (tradicion, tema, idioma, tipo, modalidad, estado, par, registro_id). 'contexto' va en el
  payload sin índice: el agente lo lee, pero no se busca por él.

Uso:
  python pipeline/ingestar_qdrant.py --estados publicado --dry-run
  python pipeline/ingestar_qdrant.py --estados publicado --coleccion politeista_v3 --alias politeista
Variables: QDRANT_URL (por defecto http://localhost:6333), QDRANT_API_KEY.
"""
import argparse
import os
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from validar_corpus import validar  # noqa: E402

CAMPOS_INDEXADOS = ["tradicion", "tema", "idioma", "tipo", "modalidad", "estado", "par", "registro_id"]
MODELO = "BAAI/bge-m3"
DIM_DENSO = 1024
LOTE = 32


def preparar(corpus: str, estados: list[str]) -> pd.DataFrame:
    df, errores, avisos = validar(corpus)
    for a in avisos:
        print("AVISO:", a)
    if errores:
        sys.exit("La validación falló; no se ingesta nada:\n - " + "\n - ".join(errores))
    sel = df[df["estado"].isin(estados)]
    if sel.empty:
        sys.exit(f"Ningún documento con estado {estados}. Estados en el corpus: {df['estado'].value_counts().to_dict()}")
    return sel


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="corpus/Politeista_Corpus_v2.tsv")
    ap.add_argument("--estados", default="publicado", help="lista separada por comas")
    ap.add_argument("--coleccion", default="politeista_v3")
    ap.add_argument("--alias", default=None, help="si se da, el alias pasa a apuntar a --coleccion")
    ap.add_argument("--dry-run", action="store_true", help="valida y cuenta, sin vectorizar ni cargar")
    args = ap.parse_args()

    sel = preparar(args.corpus, [e.strip() for e in args.estados.split(",")])
    print(f"{len(sel)} documentos a cargar ({sel['registro_id'].nunique()} registros, "
          f"{sel['tradicion'].nunique()} tradiciones)")
    print(sel.groupby(["idioma", "tipo"]).size().unstack(fill_value=0).to_string())
    if args.dry_run:
        print("dry-run: no se vectorizó ni se cargó nada.")
        return

    from qdrant_client import QdrantClient, models
    from FlagEmbedding import BGEM3FlagModel

    cliente = QdrantClient(url=os.getenv("QDRANT_URL", "http://localhost:6333"), api_key=os.getenv("QDRANT_API_KEY"))
    if not cliente.collection_exists(args.coleccion):
        cliente.create_collection(
            args.coleccion,
            vectors_config={"denso": models.VectorParams(size=DIM_DENSO, distance=models.Distance.COSINE)},
            sparse_vectors_config={"disperso": models.SparseVectorParams()},
        )
        for campo in CAMPOS_INDEXADOS:
            cliente.create_payload_index(args.coleccion, campo, models.PayloadSchemaType.KEYWORD)
        print(f"Colección creada: {args.coleccion}")

    # Saltar los puntos cuyo texto no cambió
    existentes = {}
    for i in range(0, len(sel), 256):
        ids = sel["point_id"].iloc[i:i + 256].tolist()
        for p in cliente.retrieve(args.coleccion, ids=ids, with_payload=["texto_hash"]):
            existentes[str(p.id)] = (p.payload or {}).get("texto_hash")
    nuevos = sel[sel.apply(lambda r: existentes.get(r["point_id"]) != r["texto_hash"], axis=1)]
    print(f"{len(sel) - len(nuevos)} sin cambios; {len(nuevos)} por vectorizar")

    if len(nuevos):
        modelo = BGEM3FlagModel(MODELO, use_fp16=True)
        for i in range(0, len(nuevos), LOTE):
            lote = nuevos.iloc[i:i + LOTE]
            emb = modelo.encode(lote["texto"].tolist(), return_dense=True, return_sparse=True)
            puntos = []
            for (_, r), denso, disperso in zip(lote.iterrows(), emb["dense_vecs"], emb["lexical_weights"]):
                puntos.append(models.PointStruct(
                    id=r["point_id"],
                    vector={"denso": denso.tolist(),
                            "disperso": models.SparseVector(indices=[int(k) for k in disperso],
                                                            values=[float(v) for v in disperso.values()])},
                    payload=r.drop(labels=["point_id"]).to_dict(),
                ))
            cliente.upsert(args.coleccion, points=puntos)
            print(f"  {min(i + LOTE, len(nuevos))}/{len(nuevos)}")

    if args.alias:
        cliente.update_collection_aliases(change_aliases_operations=[
            models.CreateAliasOperation(create_alias=models.CreateAlias(collection_name=args.coleccion,
                                                                        alias_name=args.alias))])
        print(f"Alias {args.alias} -> {args.coleccion}")


if __name__ == "__main__":
    main()
