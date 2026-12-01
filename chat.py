"""Conversar con Politeísta desde la terminal.

  python chat.py --sin-modelo                 # muestra qué registros elegiría, sin gastar tokens
  python chat.py                              # conversación real (requiere ANTHROPIC_API_KEY)
  python chat.py --espacio meditacion
  python chat.py --tradiciones estoicismo,taoismo

Comandos dentro del chat:
  /consulta  /meditar  /tradiciones a,b  /tradiciones (borra la elección)  /salir

En Meditación, si no hay tradición elegida, Politeísta ofrece tres opciones (ignaciana,
budista, estoica). Se responde con el número o el nombre.
"""
import argparse
import sys

from agente import config
from agente.agente import Politeista, elegir_meditacion


def imprimir_registros(registros, numerar=False):
    for i, reg in enumerate(registros, 1):
        par = f" + par {reg['par']['id']}" if "par" in reg else ""
        marca = f"{i}. " if numerar else "- "
        print(f"  {marca}{reg['id']} ({reg['capitulo']}){par}")
        print(f"      Fuente: {reg['fuente'][:200]}…")
        print(f"      Reflexión: {reg['contemporaneo']}")
        print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sin-modelo", action="store_true")
    ap.add_argument("--espacio", default="consulta", choices=["consulta", "meditacion"])
    ap.add_argument("--tradiciones", default="")
    ap.add_argument("--usuario", default="prueba_terminal")
    ap.add_argument("--plan", default="free", choices=["free", "paid"])
    args = ap.parse_args()

    agente = Politeista()
    espacio = args.espacio
    tradiciones = [t for t in args.tradiciones.split(",") if t]
    historial, usados, idioma = [], set(), "es"
    pendiente = None   # (pregunta, opciones) cuando Politeísta ofreció meditaciones
    print(f"Politeísta · espacio: {espacio} · tradiciones: {tradiciones or 'las elige Politeísta'}")
    print(f"Disponibles: {', '.join(config.TRADICIONES)}  (/salir para terminar)\n")

    while True:
        try:
            mensaje = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not mensaje:
            continue
        if mensaje == "/salir":
            break
        if mensaje == "/consulta":
            espacio, pendiente = "consulta", None; print("(espacio: consulta)"); continue
        if mensaje == "/meditar":
            espacio, pendiente = "meditacion", None; print("(espacio: meditación)"); continue
        if mensaje.startswith("/tradiciones"):
            tradiciones = [t.strip() for t in mensaje[len("/tradiciones"):].split(",") if t.strip()]
            print(f"(tradiciones: {tradiciones or 'las elige Politeísta'})"); continue

        # ¿Es la elección de meditación? Entonces se responde la pregunta original con esa tradición.
        trads_turno = tradiciones
        if pendiente:
            elegida = elegir_meditacion(mensaje, pendiente[1])
            if elegida:
                mensaje, trads_turno = pendiente[0], [elegida]
            pendiente = None   # si no eligió, se trata como una pregunta nueva

        r = agente.responder(args.usuario, mensaje, espacio, trads_turno, historial, idioma, args.plan,
                             usados, sin_modelo=args.sin_modelo)
        idioma = r.idioma

        if r.opciones:
            pendiente = (mensaje, r.opciones)
            print(r.texto)
            if args.sin_modelo:
                print("  (pasaje que se usaría con cada opción)")
                imprimir_registros(r.registros, numerar=True)
            print()
            continue

        if args.sin_modelo:
            print(f"[idioma: {r.idioma} · crisis: {r.crisis} · límite: {r.limite}]")
            if r.texto:
                print(r.texto)
            imprimir_registros(r.registros)
            continue
        print("\n" + r.texto + "\n")
        if r.llamo_modelo:
            historial += [{"role": "user", "content": mensaje}, {"role": "assistant", "content": r.texto}]


if __name__ == "__main__":
    sys.exit(main())
