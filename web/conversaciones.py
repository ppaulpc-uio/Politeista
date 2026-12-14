"""Conversaciones en curso: solo en la memoria del servidor.

Por qué en memoria y no en la base: es la promesa de privacidad. El historial (lo que el
modelo necesita para seguir el hilo, hasta 6 turnos) existe mientras la persona conversa y
desaparece a las 2 horas sin actividad, al cerrar sesión o si el servidor se reinicia.
Nunca se escribe en disco.

Por qué en el servidor y no en el navegador: si el navegador mandara el historial, cualquiera
podría inventar respuestas «de Politeísta» y meterlas en la conversación.
"""
from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field

INACTIVIDAD_SEGUNDOS = 2 * 60 * 60
MAX_POR_USUARIO = 5


@dataclass
class Conversacion:
    id: str
    usuario_id: str
    espacio: str
    tradiciones: list[str] = field(default_factory=list)
    historial: list[dict] = field(default_factory=list)
    usados: set[str] = field(default_factory=set)        # registros ya citados: no se repiten
    idioma: str = "es"
    pendiente: tuple[str, list[str]] | None = None       # (pregunta, opciones) en Meditación
    actividad: float = field(default_factory=time.monotonic)
    candado: threading.Lock = field(default_factory=threading.Lock, repr=False)


class Conversaciones:
    def __init__(self, inactividad: int = INACTIVIDAD_SEGUNDOS):
        self.inactividad = inactividad
        self._datos: dict[str, Conversacion] = {}
        self._candado = threading.Lock()

    def _limpiar(self) -> None:
        limite = time.monotonic() - self.inactividad
        for k in [k for k, c in self._datos.items() if c.actividad < limite]:
            del self._datos[k]

    def crear(self, usuario_id: str, espacio: str, tradiciones: list[str], idioma: str) -> Conversacion:
        with self._candado:
            self._limpiar()
            propias = sorted((c for c in self._datos.values() if c.usuario_id == usuario_id),
                             key=lambda c: c.actividad)
            for vieja in propias[:max(0, len(propias) - MAX_POR_USUARIO + 1)]:
                del self._datos[vieja.id]
            c = Conversacion(secrets.token_urlsafe(16), usuario_id, espacio, tradiciones, idioma=idioma)
            self._datos[c.id] = c
            return c

    def obtener(self, conv_id: str, usuario_id: str) -> Conversacion | None:
        with self._candado:
            self._limpiar()
            c = self._datos.get(conv_id)
            if c is None or c.usuario_id != usuario_id:
                return None
            c.actividad = time.monotonic()
            return c

    def borrar_de(self, usuario_id: str) -> None:
        with self._candado:
            for k in [k for k, c in self._datos.items() if c.usuario_id == usuario_id]:
                del self._datos[k]
