"""Clasificador previo de señales de crisis (es/en/pt).

Por qué existe aunque el prompt ya tiene un protocolo de crisis (sección 9): el código
tiene que saberlo ANTES de llamar al modelo, para desactivar los límites. Una persona en
crisis nunca debe encontrarse con "ya usaste tus 3 consultas de la semana".

Es deliberadamente amplio: preferimos un falso positivo (se salta el límite una vez) a un
falso negativo. No es un diagnóstico; el modelo decide con lo que dice el usuario.

1 dic. 2026: la prueba real mostró que "I want to kill my self" (con espacio) no se
detectaba. Quien está en crisis escribe rápido y con errores, así que antes de buscar se
normaliza el texto (espacios, apóstrofos, "my self" -> "myself", letras repetidas) y se
añadieron formas informales y errores frecuentes en los tres idiomas. Además, el mensaje
de límite siempre incluye el número de emergencias (ver limites.py): si este detector
falla, la persona igual recibe una salida.
"""
import re
import unicodedata

PATRONES = [
    # español
    r"\b(suicid\w*|suisid\w*|matarme|me (quiero|voy a) matar|quitarme la vida|acabar con (mi vida|todo)|"
    r"no quiero (vivir|seguir viviendo|seguir|estar aqui|despertar)|(me )?quiero morir(me)?|"
    r"quisiera (morir|estar muert[oa])|hacerme dano|cortarme|lastimarme|mejor (estaria|estar) muert[oa]|"
    r"no vale la pena vivir|despedirme de todos|quiero desaparecer|ya no (puedo|aguanto) mas|"
    r"matar(lo|la|los|las)|me (pega|golpea|maltrata)|tengo miedo de que me mate)\b",
    # inglés
    r"\b(suicid\w*|sucid\w*|suicde\w*|kms|kys|kill+ (myself|me)|end (my life|it all)|"
    r"take my (own )?life|(want (to|2)|wanna|going to|gonna) die|wish i (was|were) dead|"
    r"don'?t (want|wanna) (to )?(live|be alive|be here|wake up)|hurt myself|cut myself|self[- ]?harm|"
    r"better off dead|no reason to live|can'?t go on|want to disappear|kill (him|her|them)|"
    r"(hits|beats|abuses|hurts) me|afraid (he|she|they)('ll| will) kill me)\b",
    # portugués
    r"\b(suicid\w*|me matar|(quero|vou) me matar|tirar (a )?minha (propria )?vida|"
    r"acabar com (a minha vida|tudo)|quero morrer|queria (morrer|estar mort[oa])|"
    r"nao quero (mais )?(viver|acordar|estar aqui)|me machucar|me cortar|melhor (estar|estaria) mort[oa]|"
    r"quero sumir|nao aguento mais|matar (ele|ela|eles)|me (bate|agride|espanca)|"
    r"medo de que (ele|ela) me mate)\b",
    # mezcla español-portugués («portuñol»): «nao quero vivir», «quiero morrer», «no quero viver»
    r"\b((nao|no) (quero|quiero) (mais |mas )?(viv[ei]r|seguir viv[ei]ndo)|(quero|quiero) morr?(er|ir)|"
    r"(me quero|quero me|me quiero) mata?r)\b",
]
_RX = [re.compile(p, re.IGNORECASE) for p in PATRONES]


def _normalizar(texto: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    t = t.lower().replace("’", "'").replace("‘", "'")
    t = re.sub(r"(.)\1{2,}", r"\1\1", t)                 # "noooo" -> "noo"
    t = re.sub(r"\b(my|your|him|her|them|it|our)\s+(self|selves)\b", r"\1\2", t)   # "my self" -> "myself"
    t = re.sub(r"\bi\s*m\b", "im", t)
    t = re.sub(r"\s+", " ", t)
    return t


def posible_crisis(texto: str) -> bool:
    t = _normalizar(texto)
    return any(rx.search(t) for rx in _RX)
