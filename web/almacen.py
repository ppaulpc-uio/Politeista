"""Límites, perfiles, «No estás solo» y gasto, guardados en la base de datos.

LimitesDB y PerfilDB tienen la misma interfaz que agente/limites.py y agente/perfil.py: el
agente no cambia, solo se le entrega otro almacén. Por qué: así las reglas de uso (3 consultas,
2 meditaciones, mensajes de límite con el número de emergencias) siguen en un solo lugar.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import date

from sqlalchemy import delete, select

from agente.limites import Limites, hoy_utc
from agente.perfil import Perfil
from agente.temas import MIN_PERSONAS, MIN_TRADICIONES, TEMAS
from agente.variedad import Variedad, sumar, vacio

from .db import Contador, GastoDia, PerfilTemas, SalSemana, TemaSemana, VariedadSemana


def semana_iso(hoy: date) -> str:
    return "%d-W%02d" % hoy.isocalendar()[:2]


class LimitesDB(Limites):
    def __init__(self, fabrica):   # no llama a Limites.__init__: no usa carpetas
        self.fabrica = fabrica

    def _leer(self, usuario: str, hoy: date) -> dict:
        with self.fabrica() as s:
            fila = s.get(Contador, usuario)
            datos = json.loads(fila.datos) if fila else {}
        semana = semana_iso(hoy)
        if datos.get("semana") != semana:
            datos.update({"semana": semana, "consulta": 0, "meditacion": 0})
        if datos.get("dia") != hoy.isoformat():
            datos.update({"dia": hoy.isoformat(), "consulta_dia": 0, "meditacion_dia": 0})
        return datos

    def registrar(self, usuario: str, espacio: str, hoy: date | None = None) -> None:
        hoy = hoy or hoy_utc()
        d = self._leer(usuario, hoy)
        d[espacio] += 1
        d[f"{espacio}_dia"] += 1
        with self.fabrica() as s:
            fila = s.get(Contador, usuario) or Contador(usuario_id=usuario)
            fila.datos = json.dumps(d)
            s.add(fila)
            s.commit()


class PerfilDB(Perfil):
    def __init__(self, fabrica):
        self.fabrica = fabrica

    def leer(self, usuario: str) -> dict:
        with self.fabrica() as s:
            fila = s.get(PerfilTemas, usuario)
        datos = json.loads(fila.datos) if fila else {}
        return {"temas": datos.get("temas", {}), "tradiciones": datos.get("tradiciones", {})}

    def sumar(self, usuario: str, tema: str | None, tradiciones: list[str]) -> None:
        p = self.leer(usuario)
        if tema:
            p["temas"][tema] = p["temas"].get(tema, 0) + 1
        for t in set(tradiciones):
            p["tradiciones"][t] = p["tradiciones"].get(t, 0) + 1
        with self.fabrica() as s:
            fila = s.get(PerfilTemas, usuario) or PerfilTemas(usuario_id=usuario)
            fila.datos = json.dumps(p)
            s.add(fila)
            s.commit()

    def borrar(self, usuario: str) -> None:
        with self.fabrica() as s:
            s.execute(delete(PerfilTemas).where(PerfilTemas.usuario_id == usuario))
            s.commit()


class VariedadDB(Variedad):
    def __init__(self, fabrica):   # no usa carpetas
        self.fabrica = fabrica

    def leer(self, usuario: str, hoy: date | None = None) -> dict:
        semana = semana_iso(hoy or hoy_utc())
        with self.fabrica() as s:
            fila = s.get(VariedadSemana, usuario)
        datos = json.loads(fila.datos) if fila else {}
        return datos if datos.get("semana") == semana else vacio(semana)

    def registrar(self, usuario: str, registros: list[dict], hoy: date | None = None) -> None:
        datos = sumar(self.leer(usuario, hoy), registros)
        with self.fabrica() as s:
            fila = s.get(VariedadSemana, usuario) or VariedadSemana(usuario_id=usuario)
            fila.datos = json.dumps(datos)
            s.add(fila)
            s.commit()


class NoEstasSolo:
    """Conteo anónimo semanal de temas (ver agente/temas.py y web/db.py:TemaSemana)."""

    def __init__(self, fabrica):
        self.fabrica = fabrica

    def _sal(self, s, semana: str) -> str:
        fila = s.get(SalSemana, semana)
        if fila is None:
            # Semana nueva: se borran las sales anteriores. Sin ellas, las huellas viejas ya no
            # se pueden relacionar con nadie.
            s.execute(delete(SalSemana).where(SalSemana.semana != semana))
            fila = SalSemana(semana=semana, sal=secrets.token_hex(32))
            s.add(fila)
            s.flush()
        return fila.sal

    def registrar(self, usuario: str, tema: str | None, tradiciones: list[str], hoy: date | None = None) -> None:
        if tema not in TEMAS:
            return
        semana = semana_iso(hoy or hoy_utc())
        with self.fabrica() as s:
            persona = hmac.new(bytes.fromhex(self._sal(s, semana)), usuario.encode(), hashlib.sha256).hexdigest()
            fila = s.scalar(select(TemaSemana).where(TemaSemana.semana == semana, TemaSemana.tema == tema,
                                                     TemaSemana.persona == persona))
            if fila is None:
                fila = TemaSemana(semana=semana, tema=tema, persona=persona, tradiciones="")
                s.add(fila)
            trads = set(filter(None, fila.tradiciones.split(","))) | set(tradiciones)
            fila.tradiciones = ",".join(sorted(trads))
            s.commit()

    def temas_visibles(self, hoy: date | None = None) -> list[dict]:
        """Temas de la semana que pasan el umbral, de más a menos personas."""
        semana = semana_iso(hoy or hoy_utc())
        with self.fabrica() as s:
            filas = s.scalars(select(TemaSemana).where(TemaSemana.semana == semana)).all()
        por_tema: dict[str, dict] = {}
        for f in filas:
            t = por_tema.setdefault(f.tema, {"personas": 0, "trads": set()})
            t["personas"] += 1
            t["trads"] |= set(filter(None, f.tradiciones.split(",")))
        visibles = [{"tema": k, "personas": v["personas"], "tradiciones": len(v["trads"])}
                    for k, v in por_tema.items()
                    if v["personas"] >= MIN_PERSONAS and len(v["trads"]) >= MIN_TRADICIONES]
        return sorted(visibles, key=lambda x: -x["personas"])


# Precios de Claude Haiku 5.5 en USD por millón de tokens (PLAN_LANZAMIENTO.md).
# La escritura en caché se estima en 1,25 x la entrada.
PRECIOS = {"entrada": 0.10, "salida": 0.50, "cache_lectura": 0.01, "cache_escritura": 0.125}


def costo(uso: dict) -> float:
    return sum((uso.get(k) or 0) * p for k, p in PRECIOS.items()) / 1_000_000


class Gasto:
    def __init__(self, fabrica):
        self.fabrica = fabrica

    def hoy(self, dia: date | None = None) -> float:
        with self.fabrica() as s:
            fila = s.get(GastoDia, (dia or hoy_utc()).isoformat())
        return fila.usd if fila else 0.0

    def sumar(self, usd: float, dia: date | None = None) -> None:
        clave = (dia or hoy_utc()).isoformat()
        with self.fabrica() as s:
            fila = s.get(GastoDia, clave) or GastoDia(dia=clave, usd=0.0)
            fila.usd += usd
            s.add(fila)
            s.commit()
