"""«No estás solo» (decidido por el autor, 10 dic. 2026).

Que cada persona sepa que otras, desde otras tradiciones, están pasando por cosas parecidas.
Sin contacto entre usuarios: solo un conteo anónimo por semana.

Cómo funciona:
1. Al final de cada respuesta, el modelo escribe una etiqueta oculta <tema>clave</tema> con
   una de las claves de TEMAS. El código la quita antes de mostrar la respuesta.
   Por qué el modelo y no palabras clave: entiende «mi viejo se fue y no le dije adiós» como
   duelo aunque no aparezca la palabra. Va en la misma respuesta: no cuesta una llamada extra.
2. El back guarda solo (semana, tema, persona anónima de esa semana, tradiciones). Ver web/temas.py.
3. En cada turno, el modelo recibe los temas de la semana que pasan el umbral (al menos 5
   personas desde al menos 3 tradiciones) y los menciona solo si vienen al caso.

Lista cerrada: con temas libres saldrían mil variantes imposibles de contar.
Fuera de la lista, a propósito: salud y sexualidad (son lo más íntimo) y crisis (nunca se cuentan).
"""
from __future__ import annotations

import re

TEMAS = [
    "perdon", "duelo", "soledad", "miedo", "culpa", "sentido", "amor", "familia", "amistad",
    "trabajo", "dinero", "decisiones", "enojo", "envidia", "fe_y_duda", "cambio", "gratitud",
    "convivencia", "justicia", "paz_interior",
]
NINGUNO = "ninguno"

# Umbral de anonimato: con menos, alguien podría reconocerse en la cifra.
MIN_PERSONAS = 5
MIN_TRADICIONES = 3

_RX_TEMA = re.compile(r"<\s*tema\s*>\s*([a-z_]+)\s*<\s*/\s*tema\s*>", re.IGNORECASE)

# Si el modelo olvida la etiqueta, se usa el detector de palabras clave (idioma.detectar_tema).
DESDE_PALABRAS_CLAVE = {"perdon": "perdon", "trabajo": "trabajo", "amor": "amor", "el_otro": "convivencia"}


def separar_tema(texto: str) -> tuple[str, str | None]:
    """Quita todas las etiquetas <tema> del texto. Devuelve (texto limpio, tema válido o None)."""
    halladas = [m.lower() for m in _RX_TEMA.findall(texto)]
    limpio = _RX_TEMA.sub("", texto).rstrip()
    tema = next((t for t in reversed(halladas) if t in TEMAS), None)
    return limpio, tema


def texto_para_modelo(temas_semana: list[dict]) -> str:
    """Lo que el modelo recibe en <datos_del_turno>. Solo temas que pasan el umbral."""
    if not temas_semana:
        return "(todavía no hay datos suficientes esta semana)"
    return "; ".join(f"{t['tema']}: {t['personas']} personas desde {t['tradiciones']} tradiciones"
                     for t in temas_semana)
