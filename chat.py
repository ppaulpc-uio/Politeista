"""Conversar con Politeísta desde la terminal.

  python chat.py --sin-modelo                 # muestra qué registros elegiría, sin gastar tokens
  python chat.py                              # conversación real (requiere ANTHROPIC_API_KEY)
  python chat.py --espacio meditacion
  python chat.py --tradiciones estoicismo,taoismo

Comandos dentro del chat:
  /consulta  /meditar  /tradiciones a,b  /tradiciones (borra la elección)  /salir
"""
import argparse
import sys

from agente import config
from agente.agente import Politeista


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
            espacio = "consulta"; print("(espacio: consulta)"); continue
        if mensaje == "/meditar":
            espacio = "meditacion"; print("(espacio: meditación)"); continue
        if mensaje.startswith("/tradiciones"):
            tradiciones = [t.strip() for t in mensaje[len("/tradiciones"):].split(",") if t.strip()]
            print(f"(tradiciones: {tradiciones or 'las elige Politeísta'})"); continue

        r = agente.responder(args.usuario, mensaje, espacio, tradiciones, historial, idioma, args.plan,
                             usados, sin_modelo=args.sin_modelo)
        idioma = r.idioma
        if args.sin_modelo:
            print(f"[idioma: {r.idioma} · crisis: {r.crisis} · límite: {r.limite}]")
            if r.texto:
                print(r.texto)
            for reg in r.registros:
                par = f" + par {reg['par']['id']}" if "par" in reg else ""
                print(f"  - {reg['id']} ({reg['capitulo']}){par}: {reg['fuente'][:110]}…")
            print()
            continue
        print("\n" + r.texto + "\n")
        if r.llamo_modelo:
            historial += [{"role": "user", "content": mensaje}, {"role": "assistant", "content": r.texto}]


if __name__ == "__main__":
    sys.exit(main())
