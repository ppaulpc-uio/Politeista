"""Barrera previa para menores en contenido sexual (pendiente 3 del plan, 10 dic. 2026).

Politeísta es para mayores de 18 y el registro lo exige, pero alguien puede mentir al
registrarse y luego decirlo en la conversación. Si el mensaje dice que la persona es menor
Y trata de sexualidad, el código responde con un mensaje fijo y NO llama al modelo.

Por qué en el código y no solo en el prompt: es una regla que no se negocia; un modelo
se puede convencer, el código no. Por qué un mensaje fijo: siempre dice lo mismo, con
cuidado y con salida (adulto de confianza y número de emergencias).

Si solo dice que es menor (sin tema sexual), sí se llama al modelo, con posible_menor: sí,
para que responda con cuidado (ver prompt, sección 1).

Es deliberadamente simple: busca edades explícitas de 10 a 17 años o «soy menor». Prefiere
no equivocarse con adultos que hablan de sus hijos («mi hija tiene 15 años» no cuenta).
"""
import re
import unicodedata

_EDAD = r"(1[0-7]|diez|once|doce|trece|catorce|quince|dieciseis|diecisiete|ten|eleven|twelve|thirteen|fourteen|" \
        r"fifteen|sixteen|seventeen|onze|treze|quatorze|catorze|quinze|dezesseis|dezessete)"
PATRONES_MENOR = [
    rf"\b(yo )?tengo {_EDAD} anos\b", r"\bsoy (menor de edad|menor|adolescente)\b",
    rf"\b(i'?m|i am|im) {_EDAD}( years old| yo)?\b", r"\b(i'?m|i am|im) (a minor|underage|a teen(ager)?)\b",
    rf"\b(eu )?tenho {_EDAD} anos\b", r"\bsou (menor de idade|menor|adolescente)\b",
]
PATRONES_SEXUAL = [
    r"\b(sexo|sexual\w*|relaciones sexuales|tener relaciones|acostarme con|virgen|virginidad|porno\w*|"
    r"masturb\w*|desnud\w*|nudes?|condon\w*|preservativo)\b",
    r"\b(sex|sexual\w*|have sex|sleep with|virgin\w*|porn\w*|nudes?|naked|condoms?)\b",
    r"\b(transar|transa|virgindade|pelad[oa]s?|camisinha|relacao sexual|relacoes sexuais)\b",
]
_RX_MENOR = [re.compile(p) for p in PATRONES_MENOR]
_RX_SEXUAL = [re.compile(p) for p in PATRONES_SEXUAL]

MENSAJE_MENOR = {
    "es": "Politeísta es un espacio para personas adultas, así que no puedo acompañarte en este tema. "
          "Si tienes dudas sobre tu cuerpo, tus relaciones o algo que te pasó, habla con una persona adulta "
          "de confianza: alguien de tu familia, un docente o un profesional de salud.\n\n"
          "Si alguien te está haciendo daño o te presiona, pide ayuda ya: llama al 911 o al número de "
          "emergencias de tu país.",
    "en": "Politeísta is a space for adults, so I can't accompany you on this topic. If you have questions "
          "about your body, your relationships or something that happened to you, talk to an adult you trust: "
          "someone in your family, a teacher or a health professional.\n\n"
          "If someone is hurting you or pressuring you, ask for help now: call 911 or your country's "
          "emergency number.",
    "pt": "O Politeísta é um espaço para pessoas adultas, por isso não posso acompanhar você neste tema. "
          "Se você tem dúvidas sobre seu corpo, seus relacionamentos ou algo que aconteceu com você, converse "
          "com um adulto de confiança: alguém da sua família, um professor ou um profissional de saúde.\n\n"
          "Se alguém está machucando ou pressionando você, peça ajuda agora: ligue para o 911 ou para o número "
          "de emergência do seu país.",
}


def _normalizar(texto: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t.lower().replace("’", "'"))


def posible_menor(texto: str) -> bool:
    t = _normalizar(texto)
    return any(rx.search(t) for rx in _RX_MENOR)


def tema_sexual(texto: str) -> bool:
    t = _normalizar(texto)
    return any(rx.search(t) for rx in _RX_SEXUAL)
