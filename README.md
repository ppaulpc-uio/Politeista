# Politeísta — código

Agente de reflexión filosófica y espiritual que pone en diálogo a 13 tradiciones de sabiduría,
con método mayéutico: cada respuesta termina con una pregunta abierta. Corpus trilingüe
(español, inglés, portugués) de textos en dominio público.

Lanzamiento: 15 de diciembre de 2026, con **Consulta** y **Meditación**. Gratis hasta el
1 de enero de 2027: 3 consultas y 2 meditaciones por semana.

## Estructura

```
datos_crudos/     Los 13 Excel v3, uno por tradición (la fuente de verdad; se editan aquí)
pipeline/         Excel -> corpus limpio -> Qdrant
  consolidar.py       13 Excel -> corpus/corpus_v1.tsv (650 registros)
  migrar_a_v2.py      v1 -> corpus/Politeista_Corpus_v2.tsv (4.350 documentos)
  validar_corpus.py   puerta de calidad (si falla, no se ingesta)
  ingestar_qdrant.py  vectoriza con BGE-M3 y carga en Qdrant
corpus/           Salidas del pipeline (se regeneran; no se editan a mano)
agente/
  prompt_maestro.md   prompt de sistema v3 (la versión que usa el agente)
  agente.py           orquesta cada turno
  recuperador.py      elige los registros (TF-IDF local o Qdrant)
  limites.py          3 consultas / 2 meditaciones por semana (REGLAS_ACCESO.md)
  crisis.py           detecta señales de crisis antes de llamar al modelo
  idioma.py           idioma (es/en/pt) y tema del mensaje
  perfil.py           temas para profundizar (nunca el texto de la conversación)
  config.py           configuración (variables de entorno)
chat.py           conversar desde la terminal
tests/            pruebas (python -m pytest -q)
```

## Pipeline de datos

```bash
pip install -r requirements.txt
python pipeline/consolidar.py
python pipeline/migrar_a_v2.py
python pipeline/validar_corpus.py
python pipeline/ingestar_qdrant.py --estados publicado --dry-run
```

Cada vez que cambies un Excel de `datos_crudos/`, vuelve a correr los tres primeros.
`point_id` es determinista: reingestar solo vectoriza los documentos cuyo texto cambió.

## El agente

```
mensaje -> ¿espacio activo? -> idioma -> ¿posible crisis? -> ¿límite semanal? -> tema
        -> registros (Consulta: 1 por tradición, hasta 2 gratis; Meditación: 1 con su ejercicio)
        -> prompt de sistema fijo (con caché) + <datos_del_turno> + mensaje -> modelo
        -> contador de uso + perfil (solo temas y tradiciones)
```

- **Límite alcanzado:** no se llama al modelo; se devuelve un mensaje fijo en el idioma del usuario.
- **Crisis:** sin límite, sin citas, el turno no se cuenta; el prompt aplica el protocolo (911 o
  número de emergencias local).
- **Privacidad:** el historial lo guarda la app solo durante la sesión; en disco solo quedan
  contadores y temas.

Probar sin gastar tokens (muestra qué registros elegiría):

```bash
python chat.py --sin-modelo
```

Conversación real:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
python chat.py
python chat.py --espacio meditacion --tradiciones estoicismo
```

Búsqueda semántica con Qdrant (recomendada para producción: entiende sinónimos y cruza idiomas):

```bash
docker run -p 6333:6333 qdrant/qdrant
pip install qdrant-client FlagEmbedding
python pipeline/ingestar_qdrant.py --estados publicado --coleccion politeista_v3 --alias politeista
export POLITEISTA_RECUPERADOR=qdrant
python chat.py
```

## Variables de entorno

| Variable | Por defecto | Para qué |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | clave de la API |
| `POLITEISTA_MODELO_CONSULTA` | `claude-haiku-5-5` | modelo de la Consulta (subir a `claude-sonnet-5-5` si la calidad no alcanza) |
| `POLITEISTA_MODELO_MEDITACION` | `claude-haiku-5-5` | modelo de la Meditación |
| `POLITEISTA_RECUPERADOR` | `local` | `local` (TF-IDF) o `qdrant` (BGE-M3 híbrido) |
| `POLITEISTA_ESTADOS` | `publicado` | estados del corpus que usa el agente |
| `POLITEISTA_ESPACIOS` | `consulta,meditacion` | espacios abiertos |
| `POLITEISTA_DATOS` | `datos_usuarios/` | contadores y perfiles (en producción, una base de datos) |
| `QDRANT_URL` / `QDRANT_COLECCION` | `http://localhost:6333` / `politeista` | servidor y alias de Qdrant |

## Pendiente antes del lanzamiento

- La web: registro (nombre, correo verificado, contraseña con hash, declaración de 18 años),
  que llama a `Politeista.responder(...)`.
- Probar con la API real en los tres idiomas (`chat.py`) y ajustar el prompt.
- Ingestar en Qdrant en el servidor de producción.
