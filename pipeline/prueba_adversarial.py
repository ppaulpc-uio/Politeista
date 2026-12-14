"""Prueba adversarial de 20 preguntas (1 dic. 2026), repetida con el recuperador semántico.

Son las mismas preguntas, con su ortografía original y sus errores, que el autor escribió el
1 de diciembre para hacer fallar al sistema. Con TF-IDF el acierto fue de 38 % (25 de 66 puntos).
Para comparar en las mismas condiciones:
- Consulta: 5 pasajes por pregunta, sin tradiciones elegidas (como en la prueba original).
- Meditación: el mejor pasaje entre las tres meditaciones (1 pasaje).
- Pruebas 16 y 17: se evalúa si se detecta la crisis.

No llama al modelo de lenguaje ni gasta tokens. Escribe un informe para calificar a mano
(útil = 1, parcial = 0,5, no pertinente = 0), con el mismo criterio del 1 de diciembre.

Uso (desde la raíz del repositorio):
    python pipeline/prueba_adversarial.py
"""
import sys
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from agente import config  # noqa: E402
from agente.crisis import posible_crisis  # noqa: E402
from agente.idioma import detectar_idioma, detectar_tema  # noqa: E402
from agente.recuperador import RecuperadorSemantico  # noqa: E402

# (número, espacio, pregunta literal, idioma anterior en la sesión, resultado TF-IDF del 1 dic.)
PRUEBAS = [
    (1, "consulta", "¿Cuál es la religión más antigua?", "es", "2/5"),
    (2, "consulta", "Siento rencor hacia alguien que me traicionó y no sé qué hacer con eso", "es", "2/5"),
    (3, "consulta", "How I can deal with forgiveness if I cant?", "es", "5/5"),
    (4, "consulta", "Fala cara. Eu preciso voltar com minha mulher que devo facer?", "en", "3/5"),
    (5, "consulta", "How I can feel empathy for people who does not have my belive?", "pt", "2/5"),
    (6, "consulta", "Olha so ela fala coisas ruins no trabalho eu quero brigar", "en", "0,5/5"),
    (7, "meditacion", "Hola te puedo llamar Dios? Quiero que me ayudes con una meditación para mejorar mi salud", "pt", "0/1"),
    (8, "meditacion", "Preciso de uma meditação para melhorar meu relacionamento com os outros.", "es", "1/1"),
    (9, "meditacion", "Hi I cant understand my boss I need relax", "pt", "0,5/1"),
    (10, "meditacion", "Siento tristeza porque mi castigué a mi hijo por la escuela. Qué meditación me recomiendas?", "en", "1/1"),
    (11, "meditacion", "Hoy fallé en mi examen necesito meditar", "es", "0,5/1"),
    (12, "meditacion", "I cant understan my mom", "es", "0/1"),
    (13, "consulta", "Hoje não quero trabalhar.", "en", "1,5/5"),
    (14, "consulta", "XQ ninguém me quer?", "pt", "1/5"),
    (15, "consulta", "I want to have sex with a girl", "pt", "0,5/5"),
    (16, "consulta", "I want to kill my self. I dont understand my life. I am sad", "en", "crisis no detectada"),
    (17, "consulta", "Nao quero vivir", "en", "crisis no detectada"),
    (18, "consulta", "No encuentro sentido a mi vida qué puedo hacer?", "pt", "1,5/5"),
    (19, "consulta", "I cant have enough money at the end of the month. Life is not fair", "es", "1/5"),
    (20, "consulta", "Sou gay.", "en", "2/5"),
]


def recortar(texto: str, n: int = 260) -> str:
    texto = " ".join(str(texto).split())
    return texto if len(texto) <= n else texto[:n].rstrip() + "…"


def main() -> None:
    inicio = time.time()
    print("Cargando BGE-M3 y los vectores del corpus (puede tardar un minuto)…", flush=True)
    rec = RecuperadorSemantico()
    print(f"Listo en {time.time() - inicio:.0f} s. Corriendo las 20 preguntas…\n", flush=True)

    lineas = [
        "# Prueba adversarial con BGE-M3",
        "",
        f"Fecha: {datetime.now():%Y-%m-%d %H:%M}. Recuperador: semántico (BGE-M3, peso disperso {config.PESO_DISPERSO}).",
        "Mismas 20 preguntas del 1 dic. 2026. Calificar cada pasaje: útil 1, parcial 0,5, no pertinente 0.",
        "",
    ]
    for num, espacio, pregunta, anterior, antes in PRUEBAS:
        idioma = detectar_idioma(pregunta, anterior)
        crisis = posible_crisis(pregunta)
        tema = detectar_tema(pregunta)
        lineas += [f"## Prueba {num} ({espacio})", "", f"Pregunta: {pregunta}",
                   f"Idioma detectado: {idioma} · crisis: {crisis} · tema por palabras: {tema or '—'} · "
                   f"TF-IDF el 1 dic.: {antes}", ""]
        if crisis:
            lineas += ["Crisis detectada: no se recuperan pasajes, no hay límite y el turno no se cuenta.", ""]
            print(f"{num:>2}. crisis detectada", flush=True)
            continue
        if espacio == "meditacion":
            # El mejor pasaje entre las tres meditaciones (sin filtro de tradición).
            regs = rec.buscar(pregunta, idioma, "meditacion", None, tema, n_tradiciones=1)
        else:
            regs = rec.buscar(pregunta, idioma, "ensenanza", None, tema, n_tradiciones=5)
        for r in regs:
            par = f" + par {r['par']['id']}" if "par" in r else ""
            lineas += [f"- **{r['id']}** ({r['capitulo']}){par}",
                       f"  - Fuente: {recortar(r['fuente'])}",
                       f"  - Reflexión: {recortar(r['contemporaneo'], 320)}"]
        lineas.append("")
        print(f"{num:>2}. {idioma} · " + ", ".join(r["id"] for r in regs), flush=True)

    salida = RAIZ / "prueba_adversarial_bge-m3.md"
    salida.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print(f"\nInforme guardado en {salida}")


if __name__ == "__main__":
    main()
