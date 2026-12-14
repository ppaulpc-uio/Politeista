"""Correos de Politeísta: verificar la cuenta y restablecer la contraseña.

Sin servidor de correo configurado (POLITEISTA_SMTP_HOST vacío), el enlace se escribe en la
terminal: así se prueba todo en la computadora sin contratar nada. En el servidor se usa el
SMTP de un servicio de correo con plan gratuito (p. ej. Brevo o Resend, unos 100–300 correos
al día gratis, suficiente para la beta).
"""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from agente import config

log = logging.getLogger("politeista.correo")

TEXTOS = {
    "verificar": {
        "es": ("Confirma tu correo en Inteligencia espiritual",
               "Hola, {nombre}:\n\nPara empezar a conversar con la Inteligencia espiritual, confirma tu correo con este enlace "
               "(vale 48 horas):\n\n{enlace}\n\nSi no creaste esta cuenta, ignora este mensaje."),
        "en": ("Confirm your email for Spiritual Intelligence",
               "Hello, {nombre}:\n\nTo start talking with Spiritual Intelligence, confirm your email with this link "
               "(valid for 48 hours):\n\n{enlace}\n\nIf you didn't create this account, ignore this message."),
        "pt": ("Confirme seu e-mail na Inteligência espiritual",
               "Olá, {nombre}:\n\nPara começar a conversar com a Inteligência espiritual, confirme seu e-mail com este link "
               "(válido por 48 horas):\n\n{enlace}\n\nSe você não criou esta conta, ignore esta mensagem."),
    },
    "ya_registrado": {   # alguien intentó registrarse con un correo que ya tiene cuenta
        "es": ("Ya tienes una cuenta en Inteligencia espiritual",
               "Hola, {nombre}:\n\nAlguien intentó crear una cuenta con tu correo, pero ya tienes una. Si fuiste tú, "
               "entra con tu contraseña o elige una nueva con este enlace (vale 1 hora):\n\n{enlace}\n\n"
               "Si no fuiste tú, ignora este mensaje: tu cuenta sigue igual."),
        "en": ("You already have a Spiritual Intelligence account",
               "Hello, {nombre}:\n\nSomeone tried to create an account with your email, but you already have one. "
               "If it was you, sign in with your password or choose a new one with this link (valid for 1 hour):"
               "\n\n{enlace}\n\nIf it wasn't you, ignore this message: your account stays the same."),
        "pt": ("Você já tem uma conta na Inteligência espiritual",
               "Olá, {nombre}:\n\nAlguém tentou criar uma conta com seu e-mail, mas você já tem uma. Se foi você, "
               "entre com sua senha ou escolha uma nova com este link (válido por 1 hora):\n\n{enlace}\n\n"
               "Se não foi você, ignore esta mensagem: sua conta continua igual."),
    },
    "restablecer": {
        "es": ("Nueva contraseña para Inteligencia espiritual",
               "Hola, {nombre}:\n\nPara elegir una contraseña nueva, usa este enlace (vale 1 hora):\n\n{enlace}\n\n"
               "Si no lo pediste, ignora este mensaje: tu contraseña no cambia."),
        "en": ("New password for Spiritual Intelligence",
               "Hello, {nombre}:\n\nTo choose a new password, use this link (valid for 1 hour):\n\n{enlace}\n\n"
               "If you didn't ask for it, ignore this message: your password stays the same."),
        "pt": ("Nova senha para a Inteligência espiritual",
               "Olá, {nombre}:\n\nPara escolher uma nova senha, use este link (válido por 1 hora):\n\n{enlace}\n\n"
               "Se você não pediu, ignore esta mensagem: sua senha continua a mesma."),
    },
}


def enviar(destino: str, tipo: str, idioma: str, nombre: str, enlace: str) -> None:
    asunto, cuerpo = TEXTOS[tipo][idioma if idioma in ("es", "en", "pt") else "es"]
    cuerpo = cuerpo.format(nombre=nombre, enlace=enlace)
    smtp = config.SMTP
    if not smtp["host"]:
        # Modo de prueba: el enlace en la terminal (nunca en el servidor público).
        print(f"\n[correo de prueba] para {destino} · {asunto}\n{enlace}\n", flush=True)
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = smtp["remitente"], destino, asunto
    msg.set_content(cuerpo)
    try:
        with smtplib.SMTP(smtp["host"], smtp["puerto"], timeout=15) as srv:
            srv.starttls()
            if smtp["usuario"]:
                srv.login(smtp["usuario"], smtp["clave"])
            srv.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        # Solo metadatos en el registro: tipo de correo y error, nunca la dirección.
        log.error("No se pudo enviar el correo (%s): %s", tipo, type(e).__name__)
