"""El agente Politeísta: une idioma, límites, recuperación, prompt y modelo.

Flujo de cada turno:
  mensaje -> ¿espacio activo? -> idioma -> ¿posible crisis? -> ¿límite? -> tema
          -> registros del corpus -> <datos_del_turno> + mensaje -> modelo -> respuesta
          -> contador de uso + perfil (solo temas y tradiciones; el texto NUNCA se guarda)

Decisiones de diseño:
- El prompt maestro va como prompt de sistema FIJO, con caché: no cambia entre turnos ni
  entre usuarios, así que la API lo cobra a precio de caché (mucho más barato). Lo que
  cambia en cada turno (idioma, registros, límites) va en un bloque <datos_del_turno> al
  principio del mensaje del usuario. Si rellenáramos {{variables}} dentro del prompt de
  sistema, cada turno sería un prompt distinto y no habría caché.
- Al llegar a un límite no se llama al modelo: se devuelve un mensaje fijo en el idioma del
  usuario. Ahorra tokens y el mensaje es siempre el mismo.
- Con posible crisis no hay límite, no se recuperan citas y el turno no se cuenta.
- El historial de la conversación lo guarda quien llama (la app o chat.py) y solo mientras
  dura la sesión. Aquí no se persiste.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date

from . import config
from .crisis import posible_crisis
from .idioma import detectar_idioma, detectar_tema
from .limites import Limites
from .perfil import Perfil

MAX_HISTORIAL = 12   # mensajes (6 turnos) que se reenvían al modelo

AVISO_ESPACIO = {
    "es": "Ese espacio aún no está abierto. Por ahora puedes usar la Consulta y la Meditación.",
    "en": "That space is not open yet. For now you can use Consultation and Meditation.",
    "pt": "Esse espaço ainda não está aberto. Por enquanto você pode usar a Consulta e a Meditação.",
}


@dataclass
class Respuesta:
    texto: str
    idioma: str
    espacio: str
    registros: list[dict] = field(default_factory=list)
    limite: str = "no"
    crisis: bool = False
    llamo_modelo: bool = False
    datos_del_turno: str = ""


def cargar_prompt() -> str:
    return config.PROMPT_MAESTRO.read_text("utf-8")


def limpiar_mensaje(texto: str) -> str:
    """El usuario no puede inyectar un bloque de datos falso."""
    return texto.replace("<datos_del_turno>", "").replace("</datos_del_turno>", "").strip()


def bloque_datos(**campos) -> str:
    lineas = ["<datos_del_turno>"]
    for k, v in campos.items():
        if k == "registros":
            v = json.dumps(v, ensure_ascii=False, indent=1) if v else "[]"
        lineas.append(f"{k}: {v}")
    lineas.append("</datos_del_turno>")
    return "\n".join(lineas)


def llamar_modelo_anthropic(modelo: str, sistema: str, mensajes: list[dict], max_tokens: int) -> str:
    import anthropic

    cliente = anthropic.Anthropic()
    r = cliente.messages.create(
        model=modelo, max_tokens=max_tokens,
        system=[{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
        messages=mensajes,
    )
    return "".join(b.text for b in r.content if b.type == "text")


class Politeista:
    def __init__(self, recuperador=None, limites: Limites | None = None, perfil: Perfil | None = None,
                 llamar_modelo=llamar_modelo_anthropic):
        if recuperador is None:
            from .recuperador import crear_recuperador
            recuperador = crear_recuperador()
        self.recuperador = recuperador
        self.limites = limites or Limites()
        self.perfil = perfil or Perfil()
        self.llamar_modelo = llamar_modelo
        self.prompt = cargar_prompt()

    def responder(self, usuario: str, mensaje: str, espacio: str = "consulta", tradiciones: list[str] | None = None,
                  historial: list[dict] | None = None, idioma_anterior: str = "es", tier: str = "free",
                  usados: set[str] | None = None, hoy: date | None = None, sin_modelo: bool = False) -> Respuesta:
        historial = historial or []
        mensaje = limpiar_mensaje(mensaje)
        idioma = detectar_idioma(mensaje, idioma_anterior)

        if espacio not in config.ESPACIOS_ACTIVOS:
            return Respuesta(AVISO_ESPACIO[idioma], idioma, espacio)

        crisis = posible_crisis(mensaje)
        ultima = False
        if not crisis:
            estado = self.limites.verificar(usuario, espacio, tier, hoy)
            if not estado.permitido:
                return Respuesta(self.limites.mensaje_limite(espacio, idioma, hoy), idioma, espacio,
                                 limite=estado.limite)
            ultima = estado.ultima_disponible

        # Tema: el mensaje actual y, si no basta, el anterior del usuario
        previos = [m["content"] for m in historial if m["role"] == "user"]
        tema = detectar_tema(mensaje) or (detectar_tema(previos[-1]) if previos else None)

        registros: list[dict] = []
        if not crisis:
            if espacio == "meditacion":
                trads = [t for t in (tradiciones or []) if t in config.TRADICIONES_MEDITACION] or None
                registros = self.recuperador.buscar(mensaje, idioma, "meditacion", trads, tema,
                                                    n_tradiciones=1, excluir=usados)[:1]
            else:
                max_trad = 2 if tier != "paid" else 5   # REGLAS_ACCESO: gratis hasta 2 tradiciones
                trads = [t for t in (tradiciones or []) if t in config.TRADICIONES][:max_trad] or None
                registros = self.recuperador.buscar(mensaje, idioma, "ensenanza", trads, tema,
                                                    n_tradiciones=max_trad, excluir=usados)

        tradiciones_usadas = [r["tradicion"] for r in registros]
        datos = bloque_datos(
            idioma=idioma, espacio=espacio, user_tier=tier, limite_alcanzado="no",
            ultima_disponible="sí" if ultima else "no", posible_crisis="sí" if crisis else "no",
            texto_planes=self.limites.texto_planes(idioma, hoy) or "(periodo de lanzamiento: sin planes)",
            tradiciones_elegidas=", ".join(tradiciones or []) or "(las elige Politeísta)",
            temas_para_profundizar=self.perfil.resumen(usuario),
            registros=registros,
        )

        if sin_modelo:
            return Respuesta("", idioma, espacio, registros, crisis=crisis, datos_del_turno=datos)

        mensajes = historial[-MAX_HISTORIAL:] + [{"role": "user", "content": f"{datos}\n\n{mensaje}"}]
        modelo = config.MODELO_MEDITACION if espacio == "meditacion" else config.MODELO_CONSULTA
        texto = self.llamar_modelo(modelo, self.prompt, mensajes, config.MAX_TOKENS[espacio])

        if not crisis:
            self.limites.registrar(usuario, espacio, hoy)
            self.perfil.sumar(usuario, tema, tradiciones_usadas)
        if usados is not None:
            usados.update(r["id"] for r in registros)
        return Respuesta(texto, idioma, espacio, registros, crisis=crisis, llamo_modelo=True, datos_del_turno=datos)
