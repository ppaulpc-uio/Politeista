"""Paso 2 del pipeline: corpus v1 (1 fila = 1 registro) -> corpus v2 (1 fila = 1 documento).

Cada registro se abre en documentos de un solo idioma y un solo tipo, que es lo que se
vectoriza:
- enseñanza: fuente_es/en/pt + contemporaneo_es/en/pt = 6 documentos;
- meditación con ejercicio: además ejercicio_es/en/pt = 9 documentos.

Por qué un documento por idioma: el agente recupera en el idioma del usuario y cita el
fuente_* de ese idioma; mezclar idiomas en un vector empeora la búsqueda.

Metadatos que viajan con cada documento (vienen del Excel, registro por registro):
obra, traductor_edicion (el del idioma del documento), licencia, par ('sin_par' si no hay),
contexto ('sin_contexto' si no hay) y estado.

point_id es determinista (uuid5 de registro + tipo + idioma): reingestar no duplica puntos.
texto_hash permite saber qué documentos cambiaron y solo revectorizar esos.

Uso: python pipeline/migrar_a_v2.py [corpus_v1.tsv] [salida_v2.tsv]
"""
import sys
import uuid
import hashlib
from pathlib import Path

import pandas as pd

ENTRADA = Path(sys.argv[1] if len(sys.argv) > 1 else "corpus/corpus_v1.tsv")
SALIDA = Path(sys.argv[2] if len(sys.argv) > 2 else "corpus/Politeista_Corpus_v2.tsv")

IDIOMAS = ["es", "en", "pt"]
TIPOS = ["fuente", "contemporaneo", "ejercicio"]
# Fijo para siempre: si cambia, todos los point_id cambian y hay que reingestar todo.
NAMESPACE = uuid.UUID("6b1f3c2e-8d4a-4f7b-9c1e-5a0e0b0a7e15")
COLS_V2 = ["point_id", "doc_id", "registro_id", "modalidad", "tradicion", "tema", "capitulo",
           "idioma", "tipo", "texto", "obra", "traductor_edicion", "licencia", "par", "contexto",
           "estado", "texto_hash"]


def point_id(registro_id: str, tipo: str, idioma: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{registro_id}|{tipo}|{idioma}"))


def migrar(entrada: Path = ENTRADA, salida: Path = SALIDA, verbose: bool = True) -> pd.DataFrame:
    v1 = pd.read_csv(entrada, sep="\t", dtype=str, keep_default_na=False)
    filas = []
    for r in v1.to_dict("records"):
        for tipo in TIPOS:
            if tipo == "ejercicio" and not r.get("ejercicio_es"):
                continue
            for idi in IDIOMAS:
                texto = r[f"{tipo}_{idi}"]
                filas.append({
                    "point_id": point_id(r["id"], tipo, idi),
                    "doc_id": f"{r['id']}__{tipo}__{idi}",
                    "registro_id": r["id"],
                    "modalidad": r["modalidad"],
                    "tradicion": r["tradicion"],
                    "tema": r["tema"],
                    "capitulo": r["capitulo"],
                    "idioma": idi,
                    "tipo": tipo,
                    "texto": texto,
                    "obra": r.get("obra") or "por_verificar",
                    "traductor_edicion": r.get(f"traductor_edicion_{idi}") or "por_verificar",
                    "licencia": r.get("licencia") or "por_verificar",
                    "par": r.get("par") or "sin_par",
                    "contexto": r.get("contexto") or "sin_contexto",
                    "estado": r.get("estado") or "borrador",
                    "texto_hash": hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16],
                })
    v2 = pd.DataFrame(filas, columns=COLS_V2)
    salida.parent.mkdir(parents=True, exist_ok=True)
    v2.to_csv(salida, sep="\t", index=False, encoding="utf-8", lineterminator="\n")
    if verbose:
        print(f"{len(v1)} registros -> {len(v2)} documentos -> {salida}")
        print(v2.groupby(["modalidad", "tipo"]).size().to_string())
    return v2


if __name__ == "__main__":
    migrar()
