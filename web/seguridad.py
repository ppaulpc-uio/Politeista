"""Contraseñas, códigos de sesión y frenos contra abuso.

Contraseñas: scrypt, de la biblioteca estándar de Python. Por qué: es un método diseñado para
contraseñas (lento a propósito y costoso en memoria, así un robo de la base no sirve para
adivinarlas) y no añade dependencias que puedan fallar al instalar en Windows o en el servidor.

Sesiones: un código aleatorio largo en una cookie HttpOnly (el JavaScript de la página no la
puede leer). En la base solo se guarda su huella SHA-256: quien robe la base no puede
entrar con ella. Se puede cerrar una sesión borrando su fila (con JWT no se podría).
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque

SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}   # unos 16 MB y ~50 ms por intento


def cifrar_clave(clave: str) -> str:
    sal = secrets.token_bytes(16)
    h = hashlib.scrypt(clave.encode("utf-8"), salt=sal, dklen=64, maxmem=64 * 1024 * 1024, **SCRYPT)
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${sal.hex()}${h.hex()}"


def verificar_clave(clave: str, guardada: str) -> bool:
    try:
        _, n, r, p, sal, h = guardada.split("$")
        calc = hashlib.scrypt(clave.encode("utf-8"), salt=bytes.fromhex(sal), n=int(n), r=int(r), p=int(p),
                              dklen=len(h) // 2, maxmem=64 * 1024 * 1024)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(calc.hex(), h)


# Para que «correo no existe» y «contraseña incorrecta» tarden lo mismo (no revelar qué correos hay).
CLAVE_FICTICIA = cifrar_clave(secrets.token_urlsafe(16))


def nuevo_token() -> str:
    return secrets.token_urlsafe(32)


def huella(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Freno:
    """Máximo de intentos por dirección IP en una ventana de tiempo (en memoria).

    Por qué en memoria: hay un solo servidor; si se reinicia, los contadores empiezan de cero,
    lo que es aceptable para frenar bots y adivinadores de contraseñas.
    """

    def __init__(self, maximo: int, ventana_segundos: int):
        self.maximo, self.ventana = maximo, ventana_segundos
        self._intentos: dict[str, deque] = defaultdict(deque)
        self._candado = threading.Lock()

    def permitir(self, clave: str) -> bool:
        ahora = time.monotonic()
        with self._candado:
            q = self._intentos[clave]
            while q and ahora - q[0] > self.ventana:
                q.popleft()
            if len(q) >= self.maximo:
                return False
            q.append(ahora)
            return True

    def reiniciar(self) -> None:
        with self._candado:
            self._intentos.clear()
