"""Paso 1 del pipeline: une todos los Excel por tradición en un solo corpus v1 (TSV).

Por qué existe: cada Excel se hizo en momentos distintos y trae pequeñas diferencias
(temas con y sin tilde, nombres de hoja distintos, columnas opcionales). El agente
necesita UNA fuente de verdad limpia.

Reglas:
- Se leen todos los .xlsx de la carpeta, salvo los de IGNORAR (versiones antiguas).
- Las meditaciones se reconocen porque el nombre del archivo contiene "meditaci"; su id
  lleva el prefijo 'med_' (sin esto, bud_amor_001 sería a la vez enseñanza y meditación).
- Se ignoran las hojas sin columna 'id' (p. ej. la hoja LEEME).
- Un registro con alguna celda obligatoria vacía NO entra al corpus: va a pendientes.tsv.
  Así nunca se vectoriza un registro cojo.
- Columnas opcionales: ejercicio_* (solo meditaciones), par (registro complementario de
  otra fuente de la misma tradición, recíproco), contexto (nota para el agente; no se cita).
- 30 nov. 2026: se conserva la columna 'estado' del Excel (antes se perdía aquí). Vacía ->
  'borrador'. Solo valen: borrador, revisado, publicado.

Uso: python pipeline/consolidar.py [carpeta_xlsx] [salida.tsv]
"""
import sys
import re
import unicodedata
from pathlib import Path

import pandas as pd

CARPETA = Path(sys.argv[1] if len(sys.argv) > 1 else "datos_crudos")
SALIDA = Path(sys.argv[2] if len(sys.argv) > 2 else "corpus/corpus_v1.tsv")

TEXTOS = ["fuente_es", "fuente_en", "fuente_pt", "contemporaneo_es", "contemporaneo_en", "contemporaneo_pt"]
EJERCICIO = ["ejercicio_es", "ejercicio_en", "ejercicio_pt"]
METADATOS = ["obra", "traductor_edicion_es", "traductor_edicion_en", "traductor_edicion_pt",
             "licencia", "par", "contexto"]
COLS_V1 = ["id", "modalidad", "tradicion", "tema", "capitulo"] + TEXTOS + EJERCICIO + METADATOS + ["estado"]
ESTADOS = {"borrador", "revisado", "publicado"}
TEMAS = {"amor", "trabajo", "perdon", "empatia", "el_otro"}

# Versiones antiguas, sustituidas por su v3 (mismos ids, salvo erratas corregidas).
IGNORAR = {"Contexto.xlsx", "Politeista_Corpus.xlsx", "Politeista_Corpus_.xlsx", "Politeista_Corpus_Final.xlsx",
           "Inka.xlsx", "Politeista_Corpus_Tao_Perdon.xlsx", "Confucio.xlsx", "Nietzche Zaratustra.xlsx",
           "Kabbala politeista.xlsx", "Candomble.xlsx", "Popol Vuh.xlsx"}


def sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm_tema(t: str) -> str:
    return re.sub(r"[\s\-]+", "_", sin_tildes(str(t)).strip().lower())


def norm_texto(t) -> str:
    if pd.isna(t):
        return ""
    t = str(t).strip()
    return "" if t.lower() == "nan" else re.sub(r"\s+", " ", t)   # sin tabs ni saltos de línea


def leer(archivo: Path) -> pd.DataFrame:
    hojas = pd.read_excel(archivo, sheet_name=None, dtype=str)
    hojas = {n: h for n, h in hojas.items() if "id" in h.columns}   # salta hojas LEEME
    df = pd.concat(hojas.values(), ignore_index=True).dropna(how="all")
    return df[df["id"].notna()]


def consolidar(carpeta: Path = CARPETA, salida: Path = SALIDA, verbose: bool = True) -> pd.DataFrame:
    partes = []
    for ruta in sorted(carpeta.glob("*.xlsx")):
        if ruta.name in IGNORAR or ruta.name.startswith("~$"):
            continue
        df = leer(ruta)
        df["modalidad"] = "meditacion" if "meditaci" in ruta.name.lower() else "ensenanza"
        df["_origen"] = ruta.name
        partes.append(df)
    if not partes:
        sys.exit(f"No hay Excel en {carpeta}")
    corpus = pd.concat(partes, ignore_index=True)

    for c in EJERCICIO + METADATOS + ["estado"]:
        if c not in corpus.columns:
            corpus[c] = ""

    # Normalización
    corpus["tradicion"] = corpus["tradicion"].map(norm_texto).str.lower()
    corpus["tema"] = corpus["tema"].map(norm_tema)
    corpus["capitulo"] = corpus["capitulo"].map(norm_texto)
    for c in TEXTOS + EJERCICIO + METADATOS:
        corpus[c] = corpus[c].map(norm_texto)
    corpus["estado"] = corpus["estado"].map(norm_texto).str.lower().replace("", "borrador")
    corpus["id"] = corpus["id"].map(lambda i: sin_tildes(str(i)).strip().lower())
    corpus["par"] = corpus["par"].map(lambda i: sin_tildes(i).strip().lower())
    es_med = corpus["modalidad"] == "meditacion"
    corpus.loc[es_med, "id"] = "med_" + corpus.loc[es_med, "id"]

    errores = []
    dup = corpus[corpus["id"].duplicated(keep=False)]
    if not dup.empty:
        errores.append(f"ids repetidos: {sorted(dup['id'].unique())[:10]}")
    malos = corpus[~corpus["estado"].isin(ESTADOS)]
    if not malos.empty:
        errores.append(f"estado no válido: {malos[['id', 'estado']].values.tolist()[:10]}")
    temas_malos = corpus[~corpus["tema"].isin(TEMAS)]
    if not temas_malos.empty:
        errores.append(f"tema no válido: {temas_malos[['id', 'tema']].values.tolist()[:10]}")
    con_par = corpus[corpus["par"] != ""].set_index("id")["par"]
    rotos = [i for i, p in con_par.items() if con_par.get(p) != i]
    if rotos:
        errores.append(f"pares no recíprocos o inexistentes: {rotos[:10]}")
    if errores:
        sys.exit("\n".join(errores))

    # Separar incompletos. El ejercicio es parcial: o están los 3 idiomas, o ninguno.
    ej_lleno = (corpus[EJERCICIO] != "").sum(axis=1)
    incompleto = (corpus[TEXTOS + ["capitulo"]] == "").any(axis=1) | ej_lleno.isin([1, 2])
    pend = corpus[incompleto].copy()
    ok = corpus[~incompleto]

    salida.parent.mkdir(parents=True, exist_ok=True)
    ok[COLS_V1].sort_values("id").to_csv(salida, sep="\t", index=False, encoding="utf-8", lineterminator="\n")
    ruta_pend = salida.with_name("pendientes.tsv")
    pend[COLS_V1 + ["_origen"]].to_csv(ruta_pend, sep="\t", index=False, encoding="utf-8", lineterminator="\n")

    if verbose:
        print(f"Corpus: {len(ok)} registros completos -> {salida}")
        print(ok.groupby(["tradicion", "modalidad"]).size().unstack(fill_value=0).to_string())
        print("\nEstados:", ok["estado"].value_counts().to_dict())
        sin_ej = ok[(ok["modalidad"] == "meditacion") & (ok["ejercicio_es"] == "")]
        if len(sin_ej):
            print(f"AVISO: {len(sin_ej)} meditaciones sin ejercicio_*: {sin_ej.groupby('tradicion').size().to_dict()}")
        print(f"Pendientes: {len(pend)} registros con celdas vacías -> {ruta_pend}")
    return ok


if __name__ == "__main__":
    consolidar()
