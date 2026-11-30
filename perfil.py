"""Temas para profundizar: lo único que se guarda de las conversaciones.

Se suman temas y tradiciones (contadores). El texto de la conversación NUNCA se guarda:
es la promesa de privacidad de Politeísta ("nadie se entera de lo que consultas").
El usuario puede borrar su perfil (derecho de eliminación).
"""
import json
from collections import Counter
from pathlib import Path

from . import config


class Perfil:
    def __init__(self, carpeta: Path = config.DATOS_USUARIOS):
        self.carpeta = Path(carpeta) / "perfiles"
        self.carpeta.mkdir(parents=True, exist_ok=True)

    def _ruta(self, usuario: str) -> Path:
        seguro = "".join(c for c in usuario if c.isalnum() or c in "-_")[:64] or "anonimo"
        return self.carpeta / f"{seguro}.json"

    def leer(self, usuario: str) -> dict:
        ruta = self._ruta(usuario)
        return json.loads(ruta.read_text("utf-8")) if ruta.exists() else {"temas": {}, "tradiciones": {}}

    def sumar(self, usuario: str, tema: str | None, tradiciones: list[str]) -> None:
        p = self.leer(usuario)
        temas, trads = Counter(p["temas"]), Counter(p["tradiciones"])
        if tema:
            temas[tema] += 1
        trads.update(set(tradiciones))
        self._ruta(usuario).write_text(json.dumps({"temas": dict(temas), "tradiciones": dict(trads)}), "utf-8")

    def resumen(self, usuario: str) -> str:
        p = self.leer(usuario)
        if not p["temas"] and not p["tradiciones"]:
            return "ninguno todavía"
        temas = ", ".join(t for t, _ in Counter(p["temas"]).most_common(3)) or "—"
        trads = ", ".join(t for t, _ in Counter(p["tradiciones"]).most_common(4)) or "—"
        return f"temas: {temas}; tradiciones: {trads}"

    def borrar(self, usuario: str) -> None:
        self._ruta(usuario).unlink(missing_ok=True)
