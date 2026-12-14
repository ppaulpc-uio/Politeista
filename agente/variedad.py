"""Variedad semanal (decidido por el autor, 10 dic. 2026).

«Un humano tiene el mismo problema tres veces durante la semana y debe tener tres tradiciones
distintas.» Para cumplirlo, durante la semana ISO (lunes a domingo, UTC) se guarda por persona:
- qué pasajes recibió: no se le vuelven a dar esa semana;
- cuántas veces recibió cada tradición: si Politeísta elige, van primero las menos escuchadas.

Con 3 consultas de 3 tradiciones, en una semana se recorren 9 de las 10 tradiciones.

Privacidad: solo identificadores de pasajes y nombres de tradiciones, nunca el texto de la
conversación (la misma clase de dato que los «temas para profundizar»). Se borra solo cada semana.

Por qué por semana y no por tema: el tema que detecta el código es aproximado, y la misma
persona puede contar el mismo problema con otras palabras; la rotación semanal cumple la regla
en cualquier caso.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from . import config
from .limites import hoy_utc


def semana_iso(hoy: date) -> str:
    return "%d-W%02d" % hoy.isocalendar()[:2]


def vacio(semana: str) -> dict:
    return {"semana": semana, "registros": [], "tradiciones": {}}


def sumar(datos: dict, registros: list[dict]) -> dict:
    for r in registros:
        if r["id"] not in datos["registros"]:
            datos["registros"].append(r["id"])
        datos["tradiciones"][r["tradicion"]] = datos["tradiciones"].get(r["tradicion"], 0) + 1
    return datos


class Variedad:
    """Almacén en archivos JSON (chat.py y pruebas). El back usa web/almacen.py:VariedadDB."""

    def __init__(self, carpeta: Path = config.DATOS_USUARIOS):
        self.carpeta = Path(carpeta) / "variedad"
        self.carpeta.mkdir(parents=True, exist_ok=True)

    def _ruta(self, usuario: str) -> Path:
        seguro = "".join(c for c in usuario if c.isalnum() or c in "-_")[:64] or "anonimo"
        return self.carpeta / f"{seguro}.json"

    def leer(self, usuario: str, hoy: date | None = None) -> dict:
        semana = semana_iso(hoy or hoy_utc())
        ruta = self._ruta(usuario)
        datos = json.loads(ruta.read_text("utf-8")) if ruta.exists() else {}
        return datos if datos.get("semana") == semana else vacio(semana)

    def registrar(self, usuario: str, registros: list[dict], hoy: date | None = None) -> None:
        datos = sumar(self.leer(usuario, hoy), registros)
        self._ruta(usuario).write_text(json.dumps(datos), "utf-8")
