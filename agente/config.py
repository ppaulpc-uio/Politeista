"""Configuración del agente. Todo se puede cambiar con variables de entorno, sin tocar código."""
import os
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

CORPUS_V2 = Path(os.getenv("POLITEISTA_CORPUS", RAIZ / "corpus" / "Politeista_Corpus_v2.tsv"))
PROMPT_MAESTRO = Path(__file__).resolve().parent / "prompt_maestro.md"
DATOS_USUARIOS = Path(os.getenv("POLITEISTA_DATOS", RAIZ / "datos_usuarios"))

# Estados del corpus que el agente puede usar. En producción: solo 'publicado'.
ESTADOS = [e.strip() for e in os.getenv("POLITEISTA_ESTADOS", "publicado").split(",")]

# Recuperador:
# - 'local': TF-IDF, sin modelo. Solo para pruebas (38 % de acierto en la prueba del 1 dic.).
# - 'semantico': BGE-M3 en memoria, sin Qdrant (decidido el 2 dic.). Es el de producción.
# - 'qdrant': BGE-M3 con Qdrant. Se conserva por si el corpus crece mucho.
RECUPERADOR = os.getenv("POLITEISTA_RECUPERADOR", "local")
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
QDRANT_COLECCION = os.getenv("QDRANT_COLECCION", "politeista")   # alias

# Vectores BGE-M3 del corpus, calculados una vez con pipeline/vectorizar_corpus.py.
VECTORES = Path(os.getenv("POLITEISTA_VECTORES", RAIZ / "corpus" / "Politeista_vectores_bge-m3.npz"))
# Mezcla de las dos señales de BGE-M3: sentido (denso) + palabras compartidas (disperso).
# 0.3 es la proporción que recomiendan los autores del modelo; ajustar con la prueba adversarial.
PESO_DISPERSO = float(os.getenv("POLITEISTA_PESO_DISPERSO", "0.3"))
# Peso de la reflexión contemporánea frente a la cita al ordenar (10 dic. 2026, ver recuperador.py).
PESO_REFLEXION = float(os.getenv("POLITEISTA_PESO_REFLEXION", "0.6"))

# Modelos. La Consulta razona más que la Meditación, que casi solo entrega el registro:
# por eso se pueden separar (p. ej. Sonnet para Consulta y Haiku para Meditación).
MODELO_CONSULTA = os.getenv("POLITEISTA_MODELO_CONSULTA", os.getenv("POLITEISTA_MODELO", "claude-haiku-5-5"))
MODELO_MEDITACION = os.getenv("POLITEISTA_MODELO_MEDITACION", os.getenv("POLITEISTA_MODELO", "claude-haiku-5-5"))
# 1 dic. 2026: con 1200 la Consulta se cortaba (parada max_tokens con unos 150 tokens de
# texto visible). Tope amplio; la extensión real la fija el prompt. Ajustar tras medir.
MAX_TOKENS = {"consulta": 4000, "meditacion": 5000}

# Periodo de lanzamiento (REGLAS_ACCESO.md): gratis para todos, sin cobros.
LANZAMIENTO_INICIO = date(2026, 12, 15)
LANZAMIENTO_FIN = date(2027, 2, 28)   # inclusive

# Espacios activos. Laberinto, Voces y Cabaña llegan después del lanzamiento.
ESPACIOS_ACTIVOS = [e.strip() for e in os.getenv("POLITEISTA_ESPACIOS", "consulta,meditacion").split(",")]

TRADICIONES = [
    "ignaciana", "budismo", "estoicismo", "epistola_santiago", "salmos_antiguo_testamento", "coran_islam",
    "cosmovision_andina", "cosmovision_maya_popol_vuh", "kabbalah", "nietzsche", "candomble", "taoismo", "confucio",
]
# Lo que el usuario puede elegir en el front (decidido el 1 dic. 2026): las 10 tradiciones de
# la Consulta y las 3 meditaciones. Las de meditación no tienen enseñanzas en el corpus.
TRADICIONES_MEDITACION = ["budismo", "ignaciana", "estoicismo"]   # orden fijo de los botones (decidido el 14 dic. 2026)
TRADICIONES_CONSULTA = [t for t in TRADICIONES if t not in TRADICIONES_MEDITACION]
TEMAS = ["amor", "trabajo", "perdon", "empatia", "el_otro"]

# --- Back web (10 dic. 2026) --------------------------------------------------------------
# Base de datos. Por defecto SQLite en un archivo: para la beta basta y sobra (decenas o pocos
# cientos de usuarios), no ocupa RAM aparte (el servidor ya carga BGE-M3) y la copia de
# seguridad es copiar un archivo. Si algún día hace falta PostgreSQL, se cambia solo esta URL.
BASE_DATOS = os.getenv("POLITEISTA_BASE_DATOS", f"sqlite:///{(DATOS_USUARIOS / 'politeista.db').as_posix()}")
# Dirección pública de la web, para los enlaces de los correos.
URL_PUBLICA = os.getenv("POLITEISTA_URL_PUBLICA", "http://localhost:8000").rstrip("/")
# Exigir correo verificado antes de conversar (protección contra bots y cuentas falsas).
EXIGIR_VERIFICACION = os.getenv("POLITEISTA_EXIGIR_VERIFICACION", "si").lower() in ("si", "sí", "1", "true")
# Cookie solo por HTTPS. En la computadora (http://localhost) se pone en "no".
COOKIE_SEGURA = os.getenv("POLITEISTA_COOKIE_SEGURA", "si").lower() in ("si", "sí", "1", "true")
DURACION_SESION_DIAS = int(os.getenv("POLITEISTA_DURACION_SESION_DIAS", "30"))
# Tope de gasto propio en la API de Claude, en USD por día (UTC). Las crisis pueden usar hasta el doble.
TOPE_DIARIO_USD = float(os.getenv("POLITEISTA_TOPE_DIARIO_USD", "0.50"))
# Correo saliente (verificación y contraseña olvidada). Sin SMTP_HOST, el enlace se muestra
# en la terminal: sirve para probar en la computadora.
SMTP = {
    "host": os.getenv("POLITEISTA_SMTP_HOST", ""),
    "puerto": int(os.getenv("POLITEISTA_SMTP_PUERTO", "587")),
    "usuario": os.getenv("POLITEISTA_SMTP_USUARIO", ""),
    "clave": os.getenv("POLITEISTA_SMTP_CLAVE", ""),
    "remitente": os.getenv("POLITEISTA_SMTP_REMITENTE", "Politeísta <no-responder@politeista.local>"),
}
# Versión de las normas que el usuario acepta al registrarse (cambiarla si cambian las normas).
VERSION_NORMAS = os.getenv("POLITEISTA_VERSION_NORMAS", "2026-12-15")
