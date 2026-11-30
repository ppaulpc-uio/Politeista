"""Paso 3 del pipeline: puerta de calidad del corpus v2. Si hay errores, no se ingesta.

Errores (bloquean):
- columnas que faltan, celdas vacías, idioma/tipo/estado/modalidad no válidos;
- point_id o doc_id repetidos;
- registros sin sus 6 documentos (enseñanza) o 9 (meditación con ejercicio);
- 'par' que no existe o no es recíproco;
- mojibake (texto mal decodificado: 'Ã©', 'â€™'…);
- el mismo texto de fuente en dos registros de una tradición (pasaje repetido).

Avisos (no bloquean, para revisar):
- idioma dudoso según palabras frecuentes (falla con frases cortas u ortografía antigua);
- caracteres chinos/japoneses colados en un texto (pasó en Santiago: "R泛rendir");
- metadatos 'por_verificar'.

Uso: python pipeline/validar_corpus.py [corpus_v2.tsv]
"""
import re
import sys
from pathlib import Path

import pandas as pd

OBLIGATORIAS = ["point_id", "doc_id", "registro_id", "modalidad", "tradicion", "tema", "capitulo",
                "idioma", "tipo", "texto", "obra", "traductor_edicion", "licencia", "par", "contexto", "estado"]
IDIOMAS = {"es", "en", "pt"}
TIPOS = {"fuente", "contemporaneo", "ejercicio"}
ESTADOS = {"borrador", "revisado", "publicado"}
MODALIDADES = {"ensenanza", "meditacion"}
# 'Ã' seguido de un byte de continuación UTF-8 leído como latin-1, o 'â€'. No marca "Ânanda".
MOJIBAKE = re.compile(r"Ã[\u0080-¿]|â€|Â[\u0080-¿]|�")
CJK = re.compile(r"[぀-ヿ㐀-鿿]")
# Solo palabras que distinguen un idioma de los otros dos ("que", "de", "a", "se", "no"
# son comunes al español y al portugués y daban falsos positivos).
PALABRAS = {
    "es": {"el", "los", "las", "y", "en", "es", "con", "por", "del", "lo", "una", "su", "sus", "pero", "muy"},
    "en": {"the", "and", "of", "to", "is", "that", "he", "his", "not", "be", "with", "for", "it", "who", "they"},
    "pt": {"o", "os", "e", "em", "é", "com", "não", "do", "dos", "uma", "seu", "sua", "ao", "mas", "pelo"},
}


def idioma_probable(texto: str) -> str | None:
    tokens = re.findall(r"[a-záéíóúâêôãõçñü]+", texto.lower())
    if len(tokens) < 8:
        return None   # demasiado corto para opinar
    puntos = {idi: sum(t in pal for t in tokens) for idi, pal in PALABRAS.items()}
    mejor = max(puntos, key=puntos.get)
    return mejor if puntos[mejor] > 0 else None


def validar(ruta) -> tuple[pd.DataFrame, list[str], list[str]]:
    df = pd.read_csv(ruta, sep="\t", dtype=str, keep_default_na=False)
    errores, avisos = [], []

    faltan = [c for c in OBLIGATORIAS if c not in df.columns]
    if faltan:
        return df, [f"faltan columnas: {faltan}"], avisos

    vacias = df[(df[OBLIGATORIAS] == "").any(axis=1)]
    if len(vacias):
        errores.append(f"{len(vacias)} documentos con celdas vacías: {vacias['doc_id'].tolist()[:5]}")
    for col, validos in [("idioma", IDIOMAS), ("tipo", TIPOS), ("estado", ESTADOS), ("modalidad", MODALIDADES)]:
        malos = df[~df[col].isin(validos)]
        if len(malos):
            errores.append(f"{col} no válido en {len(malos)} documentos: {sorted(set(malos[col]))[:5]}")
    for col in ["point_id", "doc_id"]:
        dup = df[df[col].duplicated()]
        if len(dup):
            errores.append(f"{col} repetido: {dup[col].tolist()[:5]}")

    # 6 documentos por enseñanza, 9 por meditación con ejercicio (o 6 si aún no lo tiene)
    por_reg = df.groupby("registro_id").agg(n=("doc_id", "size"), modalidad=("modalidad", "first"))
    esperado = por_reg["modalidad"].map({"ensenanza": {6}, "meditacion": {6, 9}})
    cojos = [r for r, fila in por_reg.iterrows() if fila["n"] not in esperado[r]]
    if cojos:
        errores.append(f"registros con número de documentos incorrecto: {cojos[:5]}")

    # Pares: existen y son recíprocos
    pares = df.drop_duplicates("registro_id").set_index("registro_id")["par"]
    rotos = [r for r, p in pares.items() if p != "sin_par" and pares.get(p) != r]
    if rotos:
        errores.append(f"pares no recíprocos o inexistentes: {rotos[:5]}")

    moji = df[df["texto"].str.contains(MOJIBAKE)]
    if len(moji):
        errores.append(f"mojibake en {len(moji)} documentos: {moji['doc_id'].tolist()[:5]}")

    fuentes = df[df["tipo"] == "fuente"]
    rep = fuentes[fuentes.duplicated(["tradicion", "idioma", "texto"], keep=False)]
    if len(rep):
        errores.append(f"pasaje repetido en dos registros: {sorted(set(rep['registro_id']))[:6]}")

    cjk = df[df["texto"].str.contains(CJK)]
    if len(cjk):
        avisos.append(f"caracteres CJK en: {cjk['doc_id'].tolist()[:5]}")
    dudosos = []
    for r in df[["doc_id", "idioma", "texto"]].itertuples():
        prob = idioma_probable(r.texto)
        if prob and prob != r.idioma:
            dudosos.append(f"{r.doc_id} (parece {prob})")
    if dudosos:
        avisos.append(f"idioma dudoso en {len(dudosos)} documentos: {dudosos[:8]}")
    pv = df[(df[["obra", "traductor_edicion", "licencia"]] == "por_verificar").any(axis=1)]
    if len(pv):
        avisos.append(f"{pv['registro_id'].nunique()} registros con metadatos 'por_verificar'")
    return df, errores, avisos


if __name__ == "__main__":
    ruta = sys.argv[1] if len(sys.argv) > 1 else "corpus/Politeista_Corpus_v2.tsv"
    df, errores, avisos = validar(ruta)
    print(f"{len(df)} documentos, {df['registro_id'].nunique()} registros, "
          f"{df['tradicion'].nunique()} tradiciones; estados: {df['estado'].value_counts().to_dict()}")
    for a in avisos:
        print("AVISO:", a)
    if errores:
        print("La validación falló:")
        for e in errores:
            print(" -", e)
        sys.exit(1)
    print("Validación OK")
