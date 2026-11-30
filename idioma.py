"""Detección de idioma (es/en/pt) y de tema, sin librerías externas.

Por qué sin librerías: el mensaje del usuario es corto y solo hay tres idiomas posibles;
una lista de palabras distintivas basta y no añade dependencias ni latencia. Si el mensaje
es ambiguo (p. ej. "ok"), se mantiene el idioma anterior de la conversación.
"""
import re
import unicodedata

PALABRAS = {
    "es": {"el", "los", "las", "y", "en", "es", "con", "por", "del", "lo", "una", "su", "pero", "muy", "yo", "mi",
           "estoy", "tengo", "como", "qué", "cómo", "porque", "hermano", "hermana", "puedo", "quiero", "siento",
           "ella", "nosotros", "trabajo", "perdonar", "también", "hijo", "hija", "hoy", "esto", "eso"},
    "en": {"the", "and", "of", "to", "is", "that", "he", "his", "not", "be", "with", "for", "it", "who", "they", "i",
           "my", "me", "you", "how", "what", "can", "do", "am", "feel", "want", "should", "brother", "sister",
           "work", "forgive", "love", "she", "we", "today", "this"},
    "pt": {"o", "os", "e", "em", "é", "com", "não", "do", "dos", "uma", "seu", "sua", "ao", "mas", "eu", "meu",
           "minha", "estou", "tenho", "como", "você", "posso", "quero", "sinto", "irmão", "irmã", "trabalho",
           "perdoar", "também", "filho", "filha", "hoje", "isso", "ela", "nós", "muito", "porque"},
}
# Letras que solo aparecen en uno de los idiomas
LETRAS = {"es": "ñ¿¡", "pt": "ãõç"}

TEMAS_CLAVE = {
    "perdon": ["perdon", "perdonar", "rencor", "culpa", "ofensa", "venganza", "forgive", "forgiveness", "grudge",
               "resent", "guilt", "revenge", "perdao", "perdoar", "magoa", "vinganca", "traicion", "betray", "traicao"],
    "trabajo": ["trabajo", "jefe", "empleo", "oficina", "carrera", "despido", "work", "job", "boss", "career",
                "office", "fired", "trabalho", "chefe", "emprego", "carreira", "demissao", "proyecto", "project",
                "projeto", "negocio", "business"],
    "amor": ["amor", "pareja", "esposa", "esposo", "novia", "novio", "enamor", "love", "partner", "wife", "husband",
             "girlfriend", "boyfriend", "marriage", "matrimonio", "casamento", "namorad", "marido", "mulher"],
    "empatia": ["empatia", "comprender", "dolor", "sufre", "compasion", "empathy", "understand", "suffer", "pain",
                "compassion", "sofre", "dor", "compaixao", "duelo", "grief", "luto", "enfermo", "sick", "doente"],
    "el_otro": ["vecino", "extrano", "otro", "diferente", "sociedad", "comunidad", "neighbor", "stranger", "other",
                "different", "society", "community", "vizinho", "estranho", "outro", "sociedade", "comunidade",
                "politica", "politics", "migrante", "immigrant", "religion"],
}


def _tokens(texto: str) -> list[str]:
    return re.findall(r"[a-záéíóúâêôãõçñü]+", texto.lower())


def detectar_idioma(texto: str, anterior: str = "es") -> str:
    t = texto.lower()
    puntos = {idi: 0.0 for idi in PALABRAS}
    for idi, letras in LETRAS.items():
        puntos[idi] += 2 * sum(t.count(c) for c in letras)
    for tok in _tokens(t):
        for idi, pal in PALABRAS.items():
            if tok in pal:
                puntos[idi] += 1
    mejor = max(puntos, key=puntos.get)
    orden = sorted(puntos.values(), reverse=True)
    if orden[0] == 0 or orden[0] == orden[1]:
        return anterior
    return mejor


def sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def detectar_tema(texto: str) -> str | None:
    t = sin_tildes(texto.lower())
    puntos = {tema: sum(t.count(k) for k in claves) for tema, claves in TEMAS_CLAVE.items()}
    mejor = max(puntos, key=puntos.get)
    return mejor if puntos[mejor] > 0 else None
