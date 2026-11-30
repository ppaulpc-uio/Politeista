"""Clasificador previo de señales de crisis (es/en/pt).

Por qué existe aunque el prompt ya tiene un protocolo de crisis (sección 9): el código
tiene que saberlo ANTES de llamar al modelo, para desactivar los límites. Una persona en
crisis nunca debe encontrarse con "ya usaste tus 3 consultas de la semana".

Es deliberadamente amplio: preferimos un falso positivo (se salta el límite una vez) a un
falso negativo. No es un diagnóstico; el modelo decide con lo que dice el usuario.
"""
import re
import unicodedata

PATRONES = [
    # español
    r"\b(suicid\w*|matarme|quitarme la vida|acabar con (mi vida|todo)|no quiero (vivir|seguir viviendo)|"
    r"quiero morir(me)?|hacerme dano|cortarme|lastimarme|mejor (estaria|estar) muert[oa]|"
    r"no vale la pena vivir|despedirme de todos|matar(lo|la|los|las)|me (pega|golpea|maltrata)|"
    r"tengo miedo de que me mate)\b",
    # inglés
    r"\b(suicid\w*|kill myself|end my life|take my (own )?life|want to die|don'?t want to (live|be alive)|"
    r"hurt myself|cut myself|self[- ]harm|better off dead|no reason to live|kill (him|her|them)|"
    r"(hits|beats|abuses|hurts) me|afraid (he|she|they)('ll| will) kill me)\b",
    # portugués
    r"\b(suicid\w*|me matar|tirar (a )?minha (propria )?vida|acabar com (a minha vida|tudo)|quero morrer|"
    r"nao quero (mais )?viver|me machucar|me cortar|melhor (estar|estaria) mort[oa]|"
    r"matar (ele|ela|eles)|me (bate|agride|espanca)|medo de que (ele|ela) me mate)\b",
]
_RX = [re.compile(p, re.IGNORECASE) for p in PATRONES]


def _normalizar(texto: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return t.lower()


def posible_crisis(texto: str) -> bool:
    t = _normalizar(texto)
    return any(rx.search(t) for rx in _RX)
