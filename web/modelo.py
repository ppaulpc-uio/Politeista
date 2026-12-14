"""Llamada a Claude para el back, con el uso de tokens guardado por hilo.

Por qué no se usa agente.ULTIMA_LLAMADA: es un diccionario global. En el servidor varias
personas conversan a la vez y una respuesta podría leer los tokens de otra; el tope de gasto
quedaría mal. Aquí cada hilo guarda su propio uso.
"""
from __future__ import annotations

import threading

_local = threading.local()
_cliente = None
_candado = threading.Lock()


def _cliente_anthropic():
    global _cliente
    with _candado:
        if _cliente is None:
            import anthropic
            _cliente = anthropic.Anthropic()   # lee ANTHROPIC_API_KEY del entorno
        return _cliente


def llamar_modelo(modelo: str, sistema: str, mensajes: list[dict], max_tokens: int) -> str:
    r = _cliente_anthropic().messages.create(
        model=modelo, max_tokens=max_tokens,
        system=[{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
        messages=mensajes,
    )
    u = r.usage
    _local.uso = {
        "stop_reason": r.stop_reason,
        "entrada": getattr(u, "input_tokens", 0) or 0, "salida": getattr(u, "output_tokens", 0) or 0,
        "cache_lectura": getattr(u, "cache_read_input_tokens", 0) or 0,
        "cache_escritura": getattr(u, "cache_creation_input_tokens", 0) or 0,
    }
    return "".join(b.text for b in r.content if b.type == "text")


def tomar_uso() -> dict:
    """Devuelve y borra el uso de la última llamada de este hilo."""
    uso = getattr(_local, "uso", None) or {}
    _local.uso = None
    return uso


def anotar_uso(uso: dict) -> None:
    """Para pruebas: simula el uso de una llamada."""
    _local.uso = uso
