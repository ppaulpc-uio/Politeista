"""Base de datos del back: qué se guarda y qué no.

Se guarda:
- usuarios: nombre, correo, contraseña cifrada (nunca la contraseña), idioma, plan,
  si verificó el correo y cuándo aceptó las normas y que es mayor de 18;
- sesiones y enlaces de correo: solo su huella (hash), nunca el código en sí;
- contadores de uso y «temas para profundizar» (lo mismo que ya guardaba el agente);
- «No estás solo»: tema, semana, tradiciones y una persona anónima de esa semana;
- gasto diario en la API (para el tope de 0,50 USD).

NUNCA se guarda el texto de las conversaciones: el historial vive en memoria mientras dura
la conversación (web/conversaciones.py) y desaparece después.

Por qué SQLAlchemy: el mismo código sirve con SQLite (beta) y con PostgreSQL (si algún día
hace falta). Solo cambia config.BASE_DATOS.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (Boolean, DateTime, Float, ForeignKey, String, Text, UniqueConstraint, create_engine,
                        event)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def ahora() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)   # UTC, sin zona (igual en SQLite y Postgres)


class Base(DeclarativeBase):
    pass


class Usuario(Base):
    __tablename__ = "usuarios"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(80))
    correo: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    clave_hash: Mapped[str] = mapped_column(String(255))
    idioma: Mapped[str] = mapped_column(String(2), default="es")
    plan: Mapped[str] = mapped_column(String(10), default="free")
    verificado: Mapped[bool] = mapped_column(Boolean, default=False)
    creado: Mapped[datetime] = mapped_column(DateTime, default=ahora)
    acepto_normas: Mapped[datetime] = mapped_column(DateTime)   # y declaró ser mayor de 18
    version_normas: Mapped[str] = mapped_column(String(20))


class Sesion(Base):
    __tablename__ = "sesiones"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    usuario_id: Mapped[str] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    expira: Mapped[datetime] = mapped_column(DateTime)


class EnlaceCorreo(Base):
    """Enlaces de un solo uso: verificar el correo o restablecer la contraseña."""
    __tablename__ = "enlaces_correo"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    usuario_id: Mapped[str] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    tipo: Mapped[str] = mapped_column(String(12))    # "verificar" | "restablecer"
    expira: Mapped[datetime] = mapped_column(DateTime)
    usado: Mapped[bool] = mapped_column(Boolean, default=False)


class Contador(Base):
    """Contadores de uso (mismo formato JSON que agente/limites.py)."""
    __tablename__ = "contadores"
    usuario_id: Mapped[str] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True)
    datos: Mapped[str] = mapped_column(Text, default="{}")


class PerfilTemas(Base):
    """Temas para profundizar (mismo formato JSON que agente/perfil.py). Nunca texto."""
    __tablename__ = "perfiles"
    usuario_id: Mapped[str] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True)
    datos: Mapped[str] = mapped_column(Text, default="{}")


class VariedadSemana(Base):
    """Variedad semanal (agente/variedad.py): pasajes y tradiciones recibidos esta semana. Nunca texto."""
    __tablename__ = "variedad"
    usuario_id: Mapped[str] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True)
    datos: Mapped[str] = mapped_column(Text, default="{}")


class TemaSemana(Base):
    """«No estás solo»: una fila por persona anónima, tema y semana.

    `persona` es una huella con una sal que cambia cada semana y se borra al terminarla: sirve
    para contar personas distintas (no consultas) y, pasada la semana, ya no hay forma de saber
    a quién corresponde. No hay columna de usuario.
    """
    __tablename__ = "temas_semana"
    __table_args__ = (UniqueConstraint("semana", "tema", "persona"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    semana: Mapped[str] = mapped_column(String(8), index=True)   # "2026-W51"
    tema: Mapped[str] = mapped_column(String(20))
    persona: Mapped[str] = mapped_column(String(64))
    tradiciones: Mapped[str] = mapped_column(Text, default="")   # separadas por coma


class SalSemana(Base):
    __tablename__ = "sales_semana"
    semana: Mapped[str] = mapped_column(String(8), primary_key=True)
    sal: Mapped[str] = mapped_column(String(64))


class GastoDia(Base):
    __tablename__ = "gasto_dia"
    dia: Mapped[str] = mapped_column(String(10), primary_key=True)   # "2026-12-15" (UTC)
    usd: Mapped[float] = mapped_column(Float, default=0.0)


def crear_motor(url: str):
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        motor = create_engine(url, connect_args={"check_same_thread": False})

        @event.listens_for(motor, "connect")
        def _pragmas(conexion, _):
            c = conexion.cursor()
            c.execute("PRAGMA foreign_keys=ON")      # borrar un usuario borra todo lo suyo
            c.execute("PRAGMA journal_mode=WAL")     # lecturas y escrituras a la vez sin bloquearse
            c.close()
    else:
        motor = create_engine(url, pool_pre_ping=True)
    Base.metadata.create_all(motor)
    return motor


def crear_fabrica_sesiones(url: str):
    return sessionmaker(bind=crear_motor(url), expire_on_commit=False)
