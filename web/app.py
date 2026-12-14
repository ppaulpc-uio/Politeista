"""El back de Politeísta: la API que usa la página web.

Arrancar en la computadora (desde la raíz del repositorio):
    python -m uvicorn web.app:app --port 8000
y abrir http://localhost:8000/api/salud  (o /docs si POLITEISTA_DOCS=si).

Rutas (todas bajo /api):
  Cuenta:   POST registro · POST verificar · POST reenviar-verificacion · POST entrar · POST salir
            POST olvide · POST restablecer · GET yo · PATCH yo · DELETE cuenta
  Privacidad: GET perfil · DELETE perfil   («Lo que Politeísta guarda de ti»)
  Conversar:  GET opciones · POST conversaciones · POST conversaciones/{id}/mensajes
  Servicio:   GET salud

Decisiones:
- Los errores devuelven un código corto (p. ej. "correo_sin_verificar") y la página lo traduce
  a los tres idiomas. Así los textos de la interfaz viven en un solo lugar: el front.
- Toda petición que cambia algo exige la cabecera X-Politeista: 1. Una página ajena no puede
  añadir cabeceras a un formulario, así que no puede actuar en nombre del usuario (CSRF).
- Registrarse con un correo que ya existe responde igual que uno nuevo: nadie puede averiguar
  quién usa Politeísta probando correos. Al dueño del correo le llega un aviso.
- Nunca se escribe en los registros del servidor el texto de una conversación.
"""
from __future__ import annotations

import logging
import os
import re
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select

from agente import config
from agente.agente import MAX_TRADICIONES, Politeista, elegir_meditacion
from agente.crisis import posible_crisis
from agente.limites import AVISO_AYUDA, en_lanzamiento, hoy_utc

from . import correo, modelo
from .almacen import Gasto, LimitesDB, NoEstasSolo, PerfilDB, VariedadDB, costo
from .conversaciones import Conversaciones
from .db import EnlaceCorreo, Sesion, Usuario, ahora, crear_fabrica_sesiones
from .seguridad import CLAVE_FICTICIA, Freno, cifrar_clave, huella, nuevo_token, verificar_clave

log = logging.getLogger("politeista.web")

COOKIE = "politeista_sesion"
IDIOMAS = ("es", "en", "pt")
RX_CORREO = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
DURACION_ENLACE = {"verificar": timedelta(hours=48), "restablecer": timedelta(hours=1)}

DESCANSO = {   # tope diario de gasto alcanzado
    "es": "Politeísta ha conversado mucho hoy y necesita descansar. Vuelve mañana: tus consultas te esperan.",
    "en": "Politeísta has talked a lot today and needs to rest. Come back tomorrow: your consultations are waiting.",
    "pt": "O Politeísta conversou muito hoje e precisa descansar. Volte amanhã: suas consultas esperam por você.",
}


# --- Datos que llegan de la página ---------------------------------------------------------

class _Correo(BaseModel):
    correo: str = Field(max_length=254)

    @field_validator("correo")
    @classmethod
    def _correo(cls, v: str) -> str:
        v = v.strip().lower()
        if not RX_CORREO.match(v):
            raise ValueError("correo_invalido")
        return v


class Registro(_Correo):
    nombre: str = Field(min_length=1, max_length=80)
    contrasena: str = Field(min_length=8, max_length=200)
    idioma: str = "es"
    mayor_de_edad: bool
    acepta_normas: bool

    @field_validator("nombre")
    @classmethod
    def _nombre(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("nombre_vacio")
        return v

    @field_validator("idioma")
    @classmethod
    def _idioma(cls, v: str) -> str:
        return v if v in IDIOMAS else "es"


class Entrada(_Correo):
    contrasena: str = Field(max_length=200)


class Token(BaseModel):
    token: str = Field(max_length=100)


class NuevaClave(Token):
    contrasena: str = Field(min_length=8, max_length=200)


class CambioYo(BaseModel):
    nombre: str | None = Field(default=None, min_length=1, max_length=80)
    idioma: str | None = None


class Confirmacion(BaseModel):
    contrasena: str = Field(max_length=200)


class NuevaConversacion(BaseModel):
    espacio: str = "consulta"
    tradiciones: list[str] = Field(default_factory=list, max_length=13)


class Mensaje(BaseModel):
    texto: str = Field(default="", max_length=2000)
    eleccion: str | None = Field(default=None, max_length=30)   # botón de meditación elegido


# --- La aplicación -------------------------------------------------------------------------

def create_app(agente: Politeista | None = None, url_base_datos: str | None = None) -> FastAPI:
    fabrica = crear_fabrica_sesiones(url_base_datos or config.BASE_DATOS)
    estado = {
        "limites": LimitesDB(fabrica), "perfil": PerfilDB(fabrica), "nes": NoEstasSolo(fabrica),
        "gasto": Gasto(fabrica), "convs": Conversaciones(), "agente": agente, "variedad": VariedadDB(fabrica),
    }
    frenos = {
        "registro": Freno(5, 3600), "entrar": Freno(10, 900), "correo": Freno(5, 3600),
        "mensajes": Freno(30, 60),
    }

    @asynccontextmanager
    async def vida(app_: FastAPI):
        if estado["agente"] is None:
            # Carga el corpus y, con POLITEISTA_RECUPERADOR=semantico, BGE-M3 (unos 30 s y 2,3 GB).
            # Si faltan los vectores, el agente no arranca: nada de caer en TF-IDF sin avisar.
            estado["agente"] = Politeista(limites=estado["limites"], perfil=estado["perfil"],
                                          variedad=estado["variedad"], llamar_modelo=modelo.llamar_modelo)
        yield

    docs = os.getenv("POLITEISTA_DOCS", "no").lower() in ("si", "sí", "1")
    app = FastAPI(title="Politeísta", lifespan=vida, docs_url="/docs" if docs else None, redoc_url=None,
                  openapi_url="/openapi.json" if docs else None)
    app.state.estado, app.state.frenos, app.state.fabrica = estado, frenos, fabrica

    @app.middleware("http")
    async def cabeceras_seguridad(request: Request, call_next):
        r = await call_next(request)
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["Referrer-Policy"] = "no-referrer"   # los enlaces de correo no se filtran a otras webs
        r.headers["X-Frame-Options"] = "DENY"
        if request.url.path.startswith("/api/"):
            r.headers["Cache-Control"] = "no-store"
        else:
            # La página solo puede cargar código, estilos y datos del propio sitio.
            r.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
                "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        return r

    # --- Utilidades ---

    def ip(request: Request) -> str:
        return request.client.host if request.client else "?"

    def frenar(nombre: str, clave: str) -> None:
        if not frenos[nombre].permitir(clave):
            raise HTTPException(429, "demasiados_intentos")

    def exigir_cabecera(request: Request) -> None:
        if request.headers.get("X-Politeista") != "1":
            raise HTTPException(403, "cabecera_faltante")

    def poner_cookie(resp: Response, token: str) -> None:
        resp.set_cookie(COOKIE, token, max_age=config.DURACION_SESION_DIAS * 86400, httponly=True,
                        secure=config.COOKIE_SEGURA, samesite="lax", path="/")

    def abrir_sesion(s, usuario: Usuario, resp: Response) -> None:
        token = nuevo_token()
        s.add(Sesion(token_hash=huella(token), usuario_id=usuario.id,
                     expira=ahora() + timedelta(days=config.DURACION_SESION_DIAS)))
        s.commit()
        poner_cookie(resp, token)

    def crear_enlace(s, usuario: Usuario, tipo: str) -> str:
        s.execute(delete(EnlaceCorreo).where(EnlaceCorreo.usuario_id == usuario.id, EnlaceCorreo.tipo == tipo))
        token = nuevo_token()
        s.add(EnlaceCorreo(token_hash=huella(token), usuario_id=usuario.id, tipo=tipo,
                           expira=ahora() + DURACION_ENLACE[tipo]))
        s.commit()
        pagina = "verificar" if tipo == "verificar" else "nueva-clave"
        # Tras «#» el código no viaja al servidor: no queda en ningún registro de acceso.
        return f"{config.URL_PUBLICA}/#/{pagina}?token={token}"

    def usar_enlace(s, token: str, tipo: str) -> Usuario:
        e = s.get(EnlaceCorreo, huella(token))
        if e is None or e.tipo != tipo or e.usado or e.expira < ahora():
            raise HTTPException(400, "enlace_invalido")
        e.usado = True
        return s.get(Usuario, e.usuario_id)

    def usuario_actual(request: Request) -> Usuario:
        token = request.cookies.get(COOKIE)
        if not token:
            raise HTTPException(401, "sin_sesion")
        with fabrica() as s:
            ses = s.get(Sesion, huella(token))
            if ses is None or ses.expira < ahora():
                raise HTTPException(401, "sin_sesion")
            usuario = s.get(Usuario, ses.usuario_id)
        if usuario is None:
            raise HTTPException(401, "sin_sesion")
        return usuario

    def usuario_verificado(usuario: Usuario = Depends(usuario_actual)) -> Usuario:
        if config.EXIGIR_VERIFICACION and not usuario.verificado:
            raise HTTPException(403, "correo_sin_verificar")
        return usuario

    def max_tradiciones(usuario: Usuario) -> int:
        if en_lanzamiento(hoy_utc()):
            return MAX_TRADICIONES["lanzamiento"]
        return MAX_TRADICIONES["paid" if usuario.plan == "paid" else "free"]

    def restantes(usuario: Usuario) -> dict:
        return {e: estado["limites"].verificar(usuario.id, e, usuario.plan).restantes
                for e in config.ESPACIOS_ACTIVOS}

    # --- Servicio ---

    @app.get("/api/salud")
    def salud():
        return {"estado": "ok" if estado["agente"] is not None else "cargando",
                "recuperador": config.RECUPERADOR}

    @app.get("/api/opciones")
    def opciones():
        return {"espacios": config.ESPACIOS_ACTIVOS, "tradiciones_consulta": config.TRADICIONES_CONSULTA,
                "tradiciones_meditacion": config.TRADICIONES_MEDITACION,
                "lanzamiento": en_lanzamiento(hoy_utc()), "fin_lanzamiento": config.LANZAMIENTO_FIN.isoformat(),
                "version_normas": config.VERSION_NORMAS}

    # --- Cuenta ---

    @app.post("/api/registro", status_code=202, dependencies=[Depends(exigir_cabecera)])
    def registro(datos: Registro, request: Request):
        frenar("registro", ip(request))
        if not (datos.mayor_de_edad and datos.acepta_normas):
            raise HTTPException(400, "debe_aceptar_normas_y_edad")
        with fabrica() as s:
            existente = s.scalar(select(Usuario).where(Usuario.correo == datos.correo))
            if existente is not None:
                # Misma respuesta que un registro nuevo. Al dueño del correo se le avisa.
                enlace = crear_enlace(s, existente, "restablecer")
                correo.enviar(existente.correo, "ya_registrado", existente.idioma, existente.nombre, enlace)
                return {"estado": "revisa_tu_correo"}
            u = Usuario(id=str(uuid.uuid4()), nombre=datos.nombre, correo=datos.correo,
                        clave_hash=cifrar_clave(datos.contrasena), idioma=datos.idioma,
                        verificado=not config.EXIGIR_VERIFICACION, acepto_normas=ahora(),
                        version_normas=config.VERSION_NORMAS)
            s.add(u)
            s.commit()
            if config.EXIGIR_VERIFICACION:
                correo.enviar(u.correo, "verificar", u.idioma, u.nombre, crear_enlace(s, u, "verificar"))
        return {"estado": "revisa_tu_correo" if config.EXIGIR_VERIFICACION else "listo"}

    @app.post("/api/verificar", dependencies=[Depends(exigir_cabecera)])
    def verificar(datos: Token, response: Response):
        with fabrica() as s:
            u = usar_enlace(s, datos.token, "verificar")
            u.verificado = True
            s.commit()
            abrir_sesion(s, u, response)   # quien abre el enlace entra directamente
        return {"estado": "verificado"}

    @app.post("/api/reenviar-verificacion", status_code=202, dependencies=[Depends(exigir_cabecera)])
    def reenviar(datos: _Correo, request: Request):
        frenar("correo", ip(request))
        with fabrica() as s:
            u = s.scalar(select(Usuario).where(Usuario.correo == datos.correo))
            if u is not None and not u.verificado:
                correo.enviar(u.correo, "verificar", u.idioma, u.nombre, crear_enlace(s, u, "verificar"))
        return {"estado": "revisa_tu_correo"}

    @app.post("/api/entrar", dependencies=[Depends(exigir_cabecera)])
    def entrar(datos: Entrada, request: Request, response: Response):
        frenar("entrar", ip(request))
        with fabrica() as s:
            u = s.scalar(select(Usuario).where(Usuario.correo == datos.correo))
            ok = verificar_clave(datos.contrasena, u.clave_hash if u else CLAVE_FICTICIA)
            if u is None or not ok:
                raise HTTPException(401, "datos_incorrectos")
            if config.EXIGIR_VERIFICACION and not u.verificado:
                raise HTTPException(403, "correo_sin_verificar")
            s.execute(delete(Sesion).where(Sesion.usuario_id == u.id, Sesion.expira < ahora()))
            abrir_sesion(s, u, response)
        return {"estado": "dentro"}

    @app.post("/api/salir", dependencies=[Depends(exigir_cabecera)])
    def salir(request: Request, response: Response):
        token = request.cookies.get(COOKIE)
        if token:
            with fabrica() as s:
                ses = s.get(Sesion, huella(token))
                if ses is not None:
                    estado["convs"].borrar_de(ses.usuario_id)
                    s.delete(ses)
                    s.commit()
        response.delete_cookie(COOKIE, path="/")
        return {"estado": "fuera"}

    @app.post("/api/olvide", status_code=202, dependencies=[Depends(exigir_cabecera)])
    def olvide(datos: _Correo, request: Request):
        frenar("correo", ip(request))
        with fabrica() as s:
            u = s.scalar(select(Usuario).where(Usuario.correo == datos.correo))
            if u is not None:
                correo.enviar(u.correo, "restablecer", u.idioma, u.nombre, crear_enlace(s, u, "restablecer"))
        return {"estado": "revisa_tu_correo"}   # igual si el correo no existe

    @app.post("/api/restablecer", dependencies=[Depends(exigir_cabecera)])
    def restablecer(datos: NuevaClave, response: Response):
        with fabrica() as s:
            u = usar_enlace(s, datos.token, "restablecer")
            u.clave_hash = cifrar_clave(datos.contrasena)
            u.verificado = True   # demostró que el correo es suyo
            s.execute(delete(Sesion).where(Sesion.usuario_id == u.id))   # cierra las demás sesiones
            s.commit()
            estado["convs"].borrar_de(u.id)
            abrir_sesion(s, u, response)
        return {"estado": "clave_cambiada"}

    @app.get("/api/yo")
    def yo(usuario: Usuario = Depends(usuario_actual)):
        return {"nombre": usuario.nombre, "correo": usuario.correo, "idioma": usuario.idioma,
                "plan": usuario.plan, "verificado": usuario.verificado,
                "lanzamiento": en_lanzamiento(hoy_utc()), "max_tradiciones": max_tradiciones(usuario),
                "restantes": restantes(usuario)}

    @app.patch("/api/yo", dependencies=[Depends(exigir_cabecera)])
    def cambiar_yo(datos: CambioYo, usuario: Usuario = Depends(usuario_actual)):
        with fabrica() as s:
            u = s.get(Usuario, usuario.id)
            if datos.nombre:
                u.nombre = " ".join(datos.nombre.split()) or u.nombre
            if datos.idioma in IDIOMAS:
                u.idioma = datos.idioma
            s.commit()
        return {"estado": "guardado"}

    @app.delete("/api/cuenta", dependencies=[Depends(exigir_cabecera)])
    def borrar_cuenta(datos: Confirmacion, response: Response, usuario: Usuario = Depends(usuario_actual)):
        if not verificar_clave(datos.contrasena, usuario.clave_hash):
            raise HTTPException(401, "datos_incorrectos")
        with fabrica() as s:
            s.delete(s.get(Usuario, usuario.id))   # en cascada: sesiones, enlaces, contadores, perfil
            s.commit()
        estado["convs"].borrar_de(usuario.id)
        response.delete_cookie(COOKIE, path="/")
        return {"estado": "cuenta_borrada"}

    # --- Privacidad ---

    @app.get("/api/perfil")
    def ver_perfil(usuario: Usuario = Depends(usuario_actual)):
        """Todo lo que Politeísta guarda de las conversaciones de esta persona: temas y tradiciones."""
        return estado["perfil"].leer(usuario.id)

    @app.delete("/api/perfil", dependencies=[Depends(exigir_cabecera)])
    def borrar_perfil(usuario: Usuario = Depends(usuario_actual)):
        estado["perfil"].borrar(usuario.id)
        return {"estado": "perfil_borrado"}

    # --- Conversar ---

    @app.post("/api/conversaciones", dependencies=[Depends(exigir_cabecera)])
    def nueva_conversacion(datos: NuevaConversacion, usuario: Usuario = Depends(usuario_verificado)):
        if datos.espacio not in config.ESPACIOS_ACTIVOS:
            raise HTTPException(400, "espacio_cerrado")
        validas = config.TRADICIONES_MEDITACION if datos.espacio == "meditacion" else config.TRADICIONES_CONSULTA
        trads = list(dict.fromkeys(t for t in datos.tradiciones if t in validas))
        tope = 1 if datos.espacio == "meditacion" else max_tradiciones(usuario)
        c = estado["convs"].crear(usuario.id, datos.espacio, trads[:tope], usuario.idioma)
        return {"id": c.id, "espacio": c.espacio, "tradiciones": c.tradiciones, "restantes": restantes(usuario)}

    @app.post("/api/conversaciones/{conv_id}/mensajes", dependencies=[Depends(exigir_cabecera)])
    def mensaje(conv_id: str, datos: Mensaje, usuario: Usuario = Depends(usuario_verificado)):
        frenar("mensajes", usuario.id)
        conv = estado["convs"].obtener(conv_id, usuario.id)
        if conv is None:
            raise HTTPException(404, "conversacion_terminada")
        if estado["agente"] is None:
            raise HTTPException(503, "cargando")
        with conv.candado:   # una respuesta a la vez por conversación
            texto, trads = datos.texto.strip(), conv.tradiciones
            if conv.espacio == "meditacion" and conv.pendiente:
                pregunta, ofrecidas = conv.pendiente
                elegida = datos.eleccion if datos.eleccion in ofrecidas else elegir_meditacion(texto, ofrecidas)
                if elegida:
                    texto, trads = pregunta, [elegida]
                conv.pendiente = None   # si no eligió, es una pregunta nueva
            if not texto:
                raise HTTPException(400, "mensaje_vacio")

            # Tope de gasto diario (las crisis pueden usar hasta el doble: nunca se las deja sin respuesta).
            crisis = posible_crisis(texto)
            tope = config.TOPE_DIARIO_USD * (2 if crisis else 1)
            if estado["gasto"].hoy() >= tope:
                log.warning("Tope diario de gasto alcanzado")
                idi = conv.idioma
                return {"texto": f"{DESCANSO[idi]}\n\n{AVISO_AYUDA[idi]}", "idioma": idi, "espacio": conv.espacio,
                        "opciones": [], "limite": "tope_diario", "crisis": crisis, "citas": [],
                        "restantes": restantes(usuario)}

            modelo.tomar_uso()   # descarta restos de otra llamada en este hilo
            try:
                r = estado["agente"].responder(
                    usuario.id, texto, conv.espacio, trads, conv.historial, conv.idioma, usuario.plan,
                    conv.usados, temas_semana=estado["nes"].temas_visibles())
            except Exception as e:   # caída de la API, red, etc.: el turno no se cuenta
                log.error("Error al responder: %s", type(e).__name__)
                raise HTTPException(503, "modelo_no_disponible") from None

            conv.idioma = r.idioma
            if r.opciones:
                conv.pendiente = (texto, r.opciones)
            if r.llamo_modelo:
                estado["gasto"].sumar(costo(modelo.tomar_uso()))
                conv.historial += [{"role": "user", "content": texto}, {"role": "assistant", "content": r.texto}]
                if r.tema and not r.crisis:
                    estado["nes"].registrar(usuario.id, r.tema, [x["tradicion"] for x in r.registros])

        return {
            "texto": r.texto, "idioma": r.idioma, "espacio": r.espacio, "opciones": r.opciones,
            "limite": r.limite, "crisis": r.crisis,
            "citas": [{"id": x["id"], "tradicion": x["tradicion"], "obra": x["obra"], "capitulo": x["capitulo"]}
                      for x in r.registros] if r.llamo_modelo else [],
            "restantes": restantes(usuario),
        }

    @app.exception_handler(HTTPException)
    async def errores(_, exc: HTTPException):
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def datos_invalidos(_, exc: RequestValidationError):
        # Solo los nombres de los campos con problemas, nunca lo que el usuario escribió.
        campos = sorted({str(e["loc"][-1]) for e in exc.errors() if e.get("loc")})
        return JSONResponse({"error": "datos_invalidos", "campos": campos}, status_code=422)

    # La página (front) se servirá desde web/estatico cuando exista.
    estatico = Path(__file__).resolve().parent / "estatico"
    if estatico.is_dir():
        app.mount("/", StaticFiles(directory=estatico, html=True), name="front")
    return app


def _crear_app_por_defecto() -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return create_app()


app = _crear_app_por_defecto() if os.getenv("POLITEISTA_NO_CREAR_APP") != "1" else None
