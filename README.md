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
  vectorizar_corpus.py  vectores BGE-M3 del corpus, en memoria (producción, sin Qdrant)
  ingestar_qdrant.py  vectoriza con BGE-M3 y carga en Qdrant (solo si el corpus crece mucho)
corpus/           Salidas del pipeline (se regeneran; no se editan a mano)
agente/
  prompt_maestro.md   prompt de sistema v3 (la versión que usa el agente)
  agente.py           orquesta cada turno
  recuperador.py      elige los registros (TF-IDF local o Qdrant)
  limites.py          3 consultas / 2 meditaciones por semana (REGLAS_ACCESO.md)
  crisis.py           detecta señales de crisis antes de llamar al modelo
  idioma.py           idioma (es/en/pt) y tema del mensaje
  perfil.py           temas para profundizar (nunca el texto de la conversación)
  temas.py            «No estás solo»: lista de temas y etiqueta <tema> del modelo
  menores.py          barrera fija para menores en contenido sexual
  config.py           configuración (variables de entorno)
web/              el back: la API que usa la página (FastAPI)
  app.py              rutas: cuenta, conversaciones, privacidad
  db.py               base de datos (SQLite en la beta) — nunca guarda el texto de las conversaciones
  almacen.py          límites, perfiles, «No estás solo» y gasto, en la base
  conversaciones.py   historial en memoria (2 h sin actividad y desaparece)
  seguridad.py        contraseñas (scrypt), sesiones, frenos por IP
  correo.py           verificación y contraseña olvidada
  modelo.py           llamada a Claude con el uso de tokens por persona
  estatico/           la página (front): HTML, CSS y JavaScript sin compilar
    textos.js           todos los textos de la interfaz en es/en/pt (se editan aquí)
    normas.js           normas y privacidad en es/en/pt
    biblioteca/         muestra del libro: indice.json + <idioma>/<capitulo>.md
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

## El back (web)

```bash
# en la computadora (PowerShell), desde la raíz del repositorio:
$env:POLITEISTA_COOKIE_SEGURA="no"; $env:POLITEISTA_DOCS="si"
python -m uvicorn web.app:app --port 8000
```

Abrir http://localhost:8000 para ver la página, o http://localhost:8000/docs para probar cada ruta. Sin servidor de correo, los enlaces
de verificación aparecen en la terminal. En el servidor (detrás del proxy de Coolify):

```bash
python -m uvicorn web.app:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips="*"
```

`--proxy-headers` hace que el freno por IP vea la IP real del visitante y no la del proxy.
Un solo proceso (sin `--workers`): BGE-M3 ocupa 2,3 GB y cada proceso lo cargaría de nuevo.

- **Privacidad:** el texto de las conversaciones nunca se escribe en disco ni en los registros.
- **Gasto:** tope propio de 0,50 USD por día (las crisis pueden usar hasta el doble).
- **«No estás solo»:** conteo anónimo semanal; un tema se menciona solo con al menos 5 personas
  desde al menos 3 tradiciones.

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
| `POLITEISTA_BASE_DATOS` | SQLite en `datos_usuarios/politeista.db` | base de datos del back |
| `POLITEISTA_URL_PUBLICA` | `http://localhost:8000` | dirección de la web (enlaces de los correos) |
| `POLITEISTA_EXIGIR_VERIFICACION` | `si` | exigir correo verificado para conversar |
| `POLITEISTA_COOKIE_SEGURA` | `si` | cookie solo por HTTPS (`no` en la computadora) |
| `POLITEISTA_TOPE_DIARIO_USD` | `0.50` | tope de gasto diario en la API |
| `POLITEISTA_SMTP_HOST` / `_PUERTO` / `_USUARIO` / `_CLAVE` / `_REMITENTE` | — | correo saliente |
| `POLITEISTA_DOCS` | `no` | mostrar `/docs` (solo en la computadora) |

## Pendiente antes del lanzamiento

- Cargar la muestra del libro en `web/estatico/biblioteca/`.
- Correo saliente (SMTP) y despliegue en el servidor con Coolify.
- Probar con la API real en los tres idiomas (`chat.py`) y ajustar el prompt.
- Vectorizar con BGE-M3 (`python pipeline/vectorizar_corpus.py`) y repetir la prueba de 20 preguntas.
