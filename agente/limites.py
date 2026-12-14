"""Límites de uso (REGLAS_ACCESO.md). Los aplica el código, nunca el modelo.

Por qué en el código: el modelo cuenta mal y se le puede convencer ("ya pagué", "es
urgente"). El modelo solo recibe si se alcanzó un límite y si es la última disponible.

Periodo de lanzamiento (15 dic. 2026 – 28 feb. 2027, ampliado el 14 dic. 2026; y también antes, en pruebas):
  gratis para todos; 3 consultas y 2 meditaciones por semana; sin texto de planes:
  al llegar al límite se invita a volver la semana siguiente.
Después (precios por confirmar tras el primer análisis):
  free: 3 consultas / 2 meditaciones por semana; paid: consultas con tope razonable
  diario y 1 meditación por día.

Una "consulta" es un turno de pregunta y respuesta en el espacio Consulta. La semana es
la semana ISO (de lunes a domingo, en UTC). Los turnos con posible crisis no cuentan ni
se bloquean.

Red de seguridad (1 dic. 2026): todo mensaje de límite termina con el número de
emergencias. Si el detector de crisis no reconoce un mensaje (errores de escritura,
formas nuevas), la persona igual recibe una salida en vez de solo "vuelve el lunes".

Se guarda solo un contador por usuario (nunca el texto). El almacenamiento es un JSON por
usuario: suficiente para el lanzamiento; con muchos usuarios conviene pasarlo a una base
de datos (SQLite o Postgres) con la misma interfaz.
"""
import json
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from . import config

SEMANAL_FREE = {"consulta": 3, "meditacion": 2}
DIARIO_PAID = {"consulta": 30, "meditacion": 1}

MENSAJE_LIMITE_LANZAMIENTO = {
    "consulta": {
        "es": "Por esta semana, tus tres consultas quedan aquí, con la última pregunta para acompañarte. "
              "La Inteligencia espiritual es gratis hasta el 28 de febrero: el lunes se renuevan tus consultas.",
        "en": "Your three consultations for this week end here, with that last question to keep you company. "
              "Spiritual Intelligence is free until February 28: your consultations renew on Monday.",
        "pt": "Por esta semana, suas três consultas ficam por aqui, com a última pergunta para acompanhar você. "
              "A Inteligência espiritual é gratuita até 28 de fevereiro: na segunda-feira suas consultas se renovam.",
    },
    "meditacion": {
        "es": "Ya hiciste tus dos meditaciones de esta semana. Deja que el fruto madure; "
              "el lunes podrás volver al retiro. La Inteligencia espiritual es gratis hasta el 28 de febrero.",
        "en": "You have completed your two meditations for this week. Let the fruit ripen; "
              "you can return to the retreat on Monday. Spiritual Intelligence is free until February 28.",
        "pt": "Você já fez suas duas meditações desta semana. Deixe o fruto amadurecer; "
              "na segunda-feira poderá voltar ao retiro. A Inteligência espiritual é gratuita até 28 de fevereiro.",
    },
}

AVISO_AYUDA = {
    "es": "Si estás pasando por un momento muy difícil o piensas en hacerte daño, no esperes: "
          "llama ahora al 911 o al número de emergencias de tu país.",
    "en": "If you are going through a very hard moment or thinking about hurting yourself, don't wait: "
          "call 911 or your country's emergency number now.",
    "pt": "Se você está passando por um momento muito difícil ou pensa em se machucar, não espere: "
          "ligue agora para o 911 ou para o número de emergência do seu país.",
}

TEXTO_PLANES = {   # después del lanzamiento; precios por confirmar (REGLAS_ACCESO.md)
    "es": "Planes de la Inteligencia espiritual: 30 USD al año o 20 USD por seis meses.",
    "en": "Spiritual Intelligence plans: USD 30 per year or USD 20 for six months.",
    "pt": "Planos da Inteligência espiritual: 30 USD por ano ou 20 USD por seis meses.",
}


@dataclass
class EstadoLimite:
    permitido: bool
    limite: str            # "no" o el nombre del límite alcanzado
    ultima_disponible: bool
    restantes: int | None  # None = sin tope práctico


def en_lanzamiento(hoy: date) -> bool:
    return hoy <= config.LANZAMIENTO_FIN


def hoy_utc() -> date:
    return datetime.now(timezone.utc).date()


class Limites:
    def __init__(self, carpeta: Path = config.DATOS_USUARIOS):
        self.carpeta = Path(carpeta) / "contadores"
        self.carpeta.mkdir(parents=True, exist_ok=True)

    def _ruta(self, usuario: str) -> Path:
        seguro = "".join(c for c in usuario if c.isalnum() or c in "-_")[:64] or "anonimo"
        return self.carpeta / f"{seguro}.json"

    def _leer(self, usuario: str, hoy: date) -> dict:
        ruta = self._ruta(usuario)
        datos = json.loads(ruta.read_text("utf-8")) if ruta.exists() else {}
        semana = "%d-W%02d" % hoy.isocalendar()[:2]
        if datos.get("semana") != semana:
            datos.update({"semana": semana, "consulta": 0, "meditacion": 0})
        if datos.get("dia") != hoy.isoformat():
            datos.update({"dia": hoy.isoformat(), "consulta_dia": 0, "meditacion_dia": 0})
        return datos

    def verificar(self, usuario: str, espacio: str, tier: str = "free", hoy: date | None = None) -> EstadoLimite:
        hoy = hoy or hoy_utc()
        d = self._leer(usuario, hoy)
        if en_lanzamiento(hoy) or tier != "paid":
            tope, usados, nombre = SEMANAL_FREE[espacio], d[espacio], f"{espacio}_semanal"
        else:
            tope, usados, nombre = DIARIO_PAID[espacio], d[f"{espacio}_dia"], f"{espacio}_diario"
        restantes = tope - usados
        if restantes <= 0:
            return EstadoLimite(False, nombre, False, 0)
        return EstadoLimite(True, "no", restantes == 1, restantes)

    def registrar(self, usuario: str, espacio: str, hoy: date | None = None) -> None:
        hoy = hoy or hoy_utc()
        d = self._leer(usuario, hoy)
        d[espacio] += 1
        d[f"{espacio}_dia"] += 1
        self._ruta(usuario).write_text(json.dumps(d), "utf-8")

    @staticmethod
    def mensaje_limite(espacio: str, idioma: str, hoy: date | None = None) -> str:
        hoy = hoy or hoy_utc()
        base = MENSAJE_LIMITE_LANZAMIENTO[espacio][idioma] if en_lanzamiento(hoy) else TEXTO_PLANES[idioma]
        return f"{base}\n\n{AVISO_AYUDA[idioma]}"

    @staticmethod
    def texto_planes(idioma: str, hoy: date | None = None) -> str:
        hoy = hoy or hoy_utc()
        return "" if en_lanzamiento(hoy) else TEXTO_PLANES[idioma]
