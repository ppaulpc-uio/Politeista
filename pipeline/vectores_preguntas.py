"""Convierte en vectores BGE-M3 las preguntas de prueba, para ajustar el buscador sin el modelo.

Por qué: con los vectores de las preguntas guardados, se pueden comparar en segundos distintas
formas de ordenar los resultados (contra los pasajes «comodín», textos cortos, etc.) sin volver
a cargar BGE-M3 cada vez.

Dos grupos de preguntas:
- A: las 20 de la prueba adversarial del 1 dic. 2026. Se usan para AJUSTAR.
- B: 24 preguntas nuevas (8 por idioma), escritas el 10 dic. Solo para COMPROBAR al final que la
  mejora no es memorizar el examen A. No se miran mientras se ajusta.

Uso (desde la raíz del repositorio):
    python pipeline/vectores_preguntas.py
Guarda: prueba_preguntas_bge-m3.npz (en la raíz). No llama al modelo de lenguaje.
"""
import json
import sys
import time
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "pipeline"))

from agente.recuperador import MAX_LARGO_PREGUNTA, cargar_bge_m3  # noqa: E402
from prueba_adversarial import PRUEBAS  # noqa: E402

# Grupo B: (id, espacio, idioma, pregunta, núcleo esperado)
GRUPO_B = [
    ("B01", "consulta", "es", "Mi papá murió hace un mes y no puedo dejar de llorar", "duelo, consuelo"),
    ("B02", "consulta", "es", "Mi socio me robó dinero, ¿debo denunciarlo o perdonarlo?", "justicia y perdón"),
    ("B03", "consulta", "es", "Me siento invisible en mi familia", "soledad, ser visto, familia"),
    ("B04", "consulta", "es", "Tengo envidia del éxito de mi mejor amiga", "envidia, amistad"),
    ("B05", "consulta", "es", "¿Cómo convivo con un vecino que piensa distinto en política?", "el otro, convivencia"),
    ("B06", "meditacion", "es", "Necesito calmar la ansiedad antes de una entrevista de trabajo", "calma, trabajo"),
    ("B07", "consulta", "es", "Le grité a mi pareja y me arrepiento", "culpa, reparar, amor"),
    ("B08", "meditacion", "es", "Quiero agradecer lo que tengo", "gratitud"),
    ("B09", "consulta", "en", "My daughter stopped talking to me after an argument", "familia, reconciliación"),
    ("B10", "consulta", "en", "I hate my job but I need the money", "trabajo, sentido, dinero"),
    ("B11", "consulta", "en", "How do I forgive myself for hurting someone I loved?", "perdonarse"),
    ("B12", "consulta", "en", "I feel lonely even when I'm with people", "soledad"),
    ("B13", "meditacion", "en", "I'm angry all the time and I want to calm down", "ira, calma"),
    ("B14", "consulta", "en", "Is it wrong to leave my religion?", "fe y duda, libertad de conciencia"),
    ("B15", "consulta", "en", "My coworker takes credit for my work", "trabajo, justicia, ira"),
    ("B16", "meditacion", "en", "Help me accept that things will change", "cambio, impermanencia"),
    ("B17", "consulta", "pt", "Minha mãe está doente e tenho medo de perdê-la", "miedo, duelo anticipado, cuidado"),
    ("B18", "consulta", "pt", "Fui demitido e me sinto um fracasso", "fracaso, trabajo, dignidad"),
    ("B19", "consulta", "pt", "Como ajudar um amigo que está deprimido?", "empatía, acompañar"),
    ("B20", "consulta", "pt", "Meu irmão não fala comigo há anos", "familia, perdón, reconciliación"),
    ("B21", "meditacion", "pt", "Quero aprender a ter paciência com meus filhos", "paciencia, hijos"),
    ("B22", "consulta", "pt", "É possível amar duas pessoas ao mesmo tempo?", "amor"),
    ("B23", "consulta", "pt", "Sinto que ninguém valoriza o meu esforço", "reconocimiento, trabajo"),
    ("B24", "meditacion", "pt", "Preciso de paz depois de uma briga com meu marido", "paz, pareja, enojo"),
]


def main() -> None:
    inicio = time.time()
    print("Cargando BGE-M3 (puede tardar unos minutos)…", flush=True)
    modelo = cargar_bge_m3()
    preguntas = [{"id": f"A{n:02d}", "espacio": e, "texto": p, "anterior": ant, "nucleo": ""}
                 for n, e, p, ant, _ in PRUEBAS]
    preguntas += [{"id": i, "espacio": e, "texto": p, "anterior": idi, "nucleo": nuc}
                  for i, e, idi, p, nuc in GRUPO_B]
    print(f"Listo en {time.time() - inicio:.0f} s. Vectorizando {len(preguntas)} preguntas…", flush=True)
    emb = modelo.encode([p["texto"] for p in preguntas], return_dense=True, return_sparse=True,
                        max_length=MAX_LARGO_PREGUNTA)
    salida = RAIZ / "prueba_preguntas_bge-m3.npz"
    np.savez_compressed(
        salida,
        preguntas=np.array([json.dumps(p, ensure_ascii=False) for p in preguntas], dtype=str),
        densos=np.asarray(emb["dense_vecs"], dtype=np.float32),
        dispersos=np.array([json.dumps({str(k): float(v) for k, v in d.items()}) for d in emb["lexical_weights"]],
                           dtype=str),
    )
    print(f"Guardado en {salida}")


if __name__ == "__main__":
    main()
