"""El agente Politeísta: une idioma, límites, recuperación, prompt y modelo.

Flujo de cada turno:
  mensaje -> ¿espacio activo? -> idioma -> ¿posible crisis? -> ¿límite? -> tema
          -> registros del corpus -> <datos_del_turno> + mensaje -> modelo -> respuesta
          -> contador de uso + perfil (solo temas y tradiciones; el texto NUNCA se guarda)

Meditación en dos pasos (decidido por el autor, 1 dic. 2026):
  1. El usuario pide una meditación sin haber elegido tradición -> Politeísta NO llama al
     modelo ni cuenta el turno: ofrece las tres opciones (ignaciana, budista, estoica), cada
     una con el registro que mejor encaja con la pregunta dentro de esa tradición.
  2. El usuario elige (número o nombre) -> se llama al modelo con esa tradición.
  Así ninguna tradición desaparece por perder siempre por poco en la búsqueda, el usuario
  decide, y el paso 1 no gasta tokens.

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

10 dic. 2026:
- Barrera de menores en contenido sexual (agente/menores.py): mensaje fijo, sin modelo.
- Variedad semanal (agente/variedad.py): no se repite un pasaje en la semana y, si Politeísta
  elige, van primero las tradiciones que la persona aún no escuchó.
- «No estás solo» (agente/temas.py): el modelo recibe los temas de la semana que pasan el
  umbral y marca el tema de su respuesta con <tema>clave</tema>; el código quita la etiqueta.
"""
from __future__ import annotations

import json
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from . import config
from .crisis import posible_crisis
from .idioma import detectar_idioma, detectar_tema
from .limites import Limites, en_lanzamiento, hoy_utc
from .menores import MENSAJE_MENOR, posible_menor, tema_sexual
from .perfil import Perfil
from .variedad import Variedad
from .temas import DESDE_PALABRAS_CLAVE, separar_tema, texto_para_modelo

MAX_HISTORIAL = 12   # mensajes (6 turnos) que se reenvían al modelo

# Tradiciones por Consulta (decidido por el autor, 1 dic. 2026): gratis 1, pago hasta 3, y
# durante el lanzamiento (hasta el 28 feb. 2027; ampliado el 14 dic. 2026) 3 para todos. Cada tradición llega al modelo
# con su cita y su reflexión; el prompt pide usarlas todas.
MAX_TRADICIONES = {"free": 1, "paid": 3, "lanzamiento": 3}

AVISO_ESPACIO = {
    "es": "Ese espacio aún no está abierto. Por ahora puedes usar la Consulta y la Meditación.",
    "en": "That space is not open yet. For now you can use Consultation and Meditation.",
    "pt": "Esse espaço ainda não está aberto. Por enquanto você pode usar a Consulta e a Meditação.",
}

ETIQUETAS_MEDITACION = {
    "es": {"budismo": "Budismo", "ignaciana": "Espiritualidad ignaciana", "estoicismo": "Estoicismo"},
    "en": {"budismo": "Buddhism", "ignaciana": "Ignatian spirituality", "estoicismo": "Stoicism"},
    "pt": {"budismo": "Budismo", "ignaciana": "Espiritualidade inaciana", "estoicismo": "Estoicismo"},
}
PREGUNTA_MEDITACION = {
    "es": ("¿Qué meditación prefieres?", "Escribe el número o el nombre."),
    "en": ("Which meditation would you prefer?", "Type the number or the name."),
    "pt": ("Qual meditação você prefere?", "Escreva o número ou o nome."),
}
# Raíces que reconocen la elección en los tres idiomas (sin tildes, en minúsculas).
CLAVES_MEDITACION = {
    "ignaciana": ["ignac", "inac", "ignat", "loyola"],
    "budismo": ["budis", "buddh", "buda"],
    "estoicismo": ["estoic", "stoic"],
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
    opciones: list[str] = field(default_factory=list)   # tradiciones ofrecidas en Meditación
    tema: str | None = None   # tema de «No estás solo» (etiqueta del modelo o palabras clave)
    menor: bool = False       # el mensaje dice que la persona es menor de edad


def cargar_prompt() -> str:
    return config.PROMPT_MAESTRO.read_text("utf-8")


def limpiar_mensaje(texto: str) -> str:
    """El usuario no puede inyectar un bloque de datos falso."""
    return texto.replace("<datos_del_turno>", "").replace("</datos_del_turno>", "").strip()


def _normalizar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in sin_tildes if unicodedata.category(c) != "Mn").strip()


def texto_opciones(idioma: str, opciones: list[str]) -> str:
    """Mensaje fijo con las meditaciones disponibles, numeradas, en el idioma del usuario."""
    opciones = opciones or config.TRADICIONES_MEDITACION
    titulo, pie = PREGUNTA_MEDITACION[idioma]
    lineas = [titulo]
    lineas += [f"  {i}. {ETIQUETAS_MEDITACION[idioma][t]}" for i, t in enumerate(opciones, 1)]
    lineas.append(pie)
    return "\n".join(lineas)


def elegir_meditacion(texto: str, opciones: list[str]) -> str | None:
    """Interpreta la respuesta del usuario: '2', 'budista', 'Stoic', 'a inaciana, por favor'...
    Devuelve la tradición elegida o None si no es una elección clara."""
    t = _normalizar(texto).rstrip(".!")
    if t.isdigit() and 1 <= int(t) <= len(opciones):
        return opciones[int(t) - 1]
    halladas = [trad for trad in opciones if any(k in t for k in CLAVES_MEDITACION.get(trad, []))]
    return halladas[0] if len(halladas) == 1 else None


def bloque_datos(**campos) -> str:
    lineas = ["<datos_del_turno>"]
    for k, v in campos.items():
        if k == "registros":
            v = json.dumps(v, ensure_ascii=False, indent=1) if v else "[]"
        lineas.append(f"{k}: {v}")
    lineas.append("</datos_del_turno>")
    return "\n".join(lineas)


# Datos de la última llamada al modelo (motivo de parada, tokens). Solo metadatos, nunca
# el texto: sirven para medir el costo real y diagnosticar respuestas cortadas (1 dic. 2026).
ULTIMA_LLAMADA: dict = {}


def llamar_modelo_anthropic(modelo: str, sistema: str, mensajes: list[dict], max_tokens: int) -> str:
    import anthropic

    cliente = anthropic.Anthropic()
    r = cliente.messages.create(
        model=modelo, max_tokens=max_tokens,
        system=[{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
        messages=mensajes,
    )
    uso = r.usage
    ULTIMA_LLAMADA.clear()
    ULTIMA_LLAMADA.update(
        modelo=modelo, stop_reason=r.stop_reason,
        entrada=getattr(uso, "input_tokens", 0) or 0, salida=getattr(uso, "output_tokens", 0) or 0,
        cache_lectura=getattr(uso, "cache_read_input_tokens", 0) or 0,
        cache_escritura=getattr(uso, "cache_creation_input_tokens", 0) or 0,
        bloques=", ".join(f"{t}×{n}" for t, n in Counter(b.type for b in r.content).items()),
    )
    return "".join(b.text for b in r.content if b.type == "text")


class Politeista:
    def __init__(self, recuperador=None, limites: Limites | None = None, perfil: Perfil | None = None,
                 llamar_modelo=llamar_modelo_anthropic, variedad: Variedad | None = None):
        if recuperador is None:
            from .recuperador import crear_recuperador
            recuperador = crear_recuperador()
        self.recuperador = recuperador
        self.limites = limites or Limites()
        self.perfil = perfil or Perfil()
        self.variedad = variedad or Variedad()
        self.llamar_modelo = llamar_modelo
        self.prompt = cargar_prompt()

    def responder(self, usuario: str, mensaje: str, espacio: str = "consulta", tradiciones: list[str] | None = None,
                  historial: list[dict] | None = None, idioma_anterior: str = "es", tier: str = "free",
                  usados: set[str] | None = None, hoy: date | None = None, sin_modelo: bool = False,
                  temas_semana: list[dict] | None = None) -> Respuesta:
        """temas_semana: temas de «No estás solo» que pasan el umbral (los calcula el back)."""
        historial = historial or []
        hoy = hoy or hoy_utc()
        mensaje = limpiar_mensaje(mensaje)
        idioma = detectar_idioma(mensaje, idioma_anterior)

        if espacio not in config.ESPACIOS_ACTIVOS:
            return Respuesta(AVISO_ESPACIO[idioma], idioma, espacio)

        crisis = posible_crisis(mensaje)
        menor = posible_menor(mensaje)
        if menor and tema_sexual(mensaje) and not crisis:
            # Barrera fija: sin modelo, sin contar el turno. Con crisis manda el protocolo de crisis.
            return Respuesta(MENSAJE_MENOR[idioma], idioma, espacio, menor=True)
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
            # Variedad semanal: fuera los pasajes ya recibidos esta semana (y en esta conversación).
            semana = self.variedad.leer(usuario, hoy)
            excluir = set(usados or set()) | set(semana["registros"])
            uso = semana["tradiciones"]
            if espacio == "meditacion":
                trads = [t for t in (tradiciones or []) if t in config.TRADICIONES_MEDITACION] or None
                if not trads:
                    # Paso 1: ofrecer las tres meditaciones. Sin modelo y sin contar el turno.
                    ofrecidos = self.recuperador.buscar(mensaje, idioma, "meditacion",
                                                        config.TRADICIONES_MEDITACION, tema, excluir=excluir)
                    # Siempre en el mismo orden (budismo, ignaciana, estoicismo), para que los
                    # botones y los números no cambien de lugar entre una vez y otra.
                    halladas = {r["tradicion"] for r in ofrecidos}
                    opciones = [t for t in config.TRADICIONES_MEDITACION if t in halladas] or list(config.TRADICIONES_MEDITACION)
                    return Respuesta(texto_opciones(idioma, opciones), idioma, espacio, ofrecidos,
                                     opciones=opciones)
                registros = self.recuperador.buscar(mensaje, idioma, "meditacion", trads, tema,
                                                    n_tradiciones=1, excluir=excluir)[:1]
            else:
                plan = "lanzamiento" if en_lanzamiento(hoy) else ("paid" if tier == "paid" else "free")
                max_trad = MAX_TRADICIONES[plan]
                trads = [t for t in (tradiciones or []) if t in config.TRADICIONES_CONSULTA][:max_trad] or None
                registros = self.recuperador.buscar(mensaje, idioma, "ensenanza", trads, tema,
                                                    n_tradiciones=max_trad, excluir=excluir, uso_tradiciones=uso)

        tradiciones_usadas = [r["tradicion"] for r in registros]
        datos = bloque_datos(
            idioma=idioma, espacio=espacio, user_tier=tier, limite_alcanzado="no",
            ultima_disponible="sí" if ultima else "no", posible_crisis="sí" if crisis else "no",
            posible_menor="sí" if menor else "no",
            texto_planes=self.limites.texto_planes(idioma, hoy) or "(periodo de lanzamiento: sin planes)",
            tradiciones_elegidas=", ".join(tradiciones or []) or "(las elige Politeísta)",
            temas_para_profundizar=self.perfil.resumen(usuario),
            no_estas_solo=texto_para_modelo(temas_semana or []),
            registros=registros,
        )

        if sin_modelo:
            return Respuesta("", idioma, espacio, registros, crisis=crisis, datos_del_turno=datos, menor=menor)

        mensajes = historial[-MAX_HISTORIAL:] + [{"role": "user", "content": f"{datos}\n\n{mensaje}"}]
        modelo = config.MODELO_MEDITACION if espacio == "meditacion" else config.MODELO_CONSULTA
        texto = self.llamar_modelo(modelo, self.prompt, mensajes, config.MAX_TOKENS[espacio])
        texto, tema_modelo = separar_tema(texto)
        # Las crisis nunca se cuentan en «No estás solo».
        tema_nes = None if crisis else (tema_modelo or DESDE_PALABRAS_CLAVE.get(tema or ""))

        if not crisis:
            self.limites.registrar(usuario, espacio, hoy)
            self.perfil.sumar(usuario, tema, tradiciones_usadas)
            self.variedad.registrar(usuario, registros, hoy)
        if usados is not None:
            usados.update(r["id"] for r in registros)
        return Respuesta(texto, idioma, espacio, registros, crisis=crisis, llamo_modelo=True, datos_del_turno=datos,
                         tema=tema_nes, menor=menor)
