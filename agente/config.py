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

# 'local' (TF-IDF, sin servidor) o 'qdrant' (BGE-M3 híbrido; requiere el corpus ingerido).
RECUPERADOR = os.getenv("POLITEISTA_RECUPERADOR", "local")
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
QDRANT_COLECCION = os.getenv("QDRANT_COLECCION", "politeista")   # alias

# Modelos. La Consulta razona más que la Meditación, que casi solo entrega el registro:
# por eso se pueden separar (p. ej. Sonnet para Consulta y Haiku para Meditación).
MODELO_CONSULTA = os.getenv("POLITEISTA_MODELO_CONSULTA", os.getenv("POLITEISTA_MODELO", "claude-haiku-5-5"))
MODELO_MEDITACION = os.getenv("POLITEISTA_MODELO_MEDITACION", os.getenv("POLITEISTA_MODELO", "claude-haiku-5-5"))
MAX_TOKENS = {"consulta": 1200, "meditacion": 2000}

# Periodo de lanzamiento (REGLAS_ACCESO.md): gratis para todos, sin cobros.
LANZAMIENTO_INICIO = date(2026, 12, 15)
LANZAMIENTO_FIN = date(2027, 1, 1)   # inclusive

# Espacios activos. Laberinto, Voces y Cabaña llegan después del lanzamiento.
ESPACIOS_ACTIVOS = [e.strip() for e in os.getenv("POLITEISTA_ESPACIOS", "consulta,meditacion").split(",")]

TRADICIONES = [
    "ignaciana", "budismo", "estoicismo", "epistola_santiago", "salmos_antiguo_testamento", "coran_islam",
    "cosmovision_andina", "cosmovision_maya_popol_vuh", "kabbalah", "nietzsche", "candomble", "taoismo", "confucio",
]
TRADICIONES_MEDITACION = ["ignaciana", "budismo", "estoicismo"]
TEMAS = ["amor", "trabajo", "perdon", "empatia", "el_otro"]
