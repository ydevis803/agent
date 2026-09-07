# Gmail Subscription Agent

Agente que revisa tu Gmail, detecta a qué newsletters y listas estás suscrito,
mide cuáles **abres**, cuáles **borras sin leer** y cuáles **mandas a spam**, te
presenta la lista con una recomendación por remitente y **prepara las acciones**
(baja, archivado, bloqueo). No toca tu cuenta hasta que apruebas el plan.

## Cómo decide

Por cada remitente detectado (cabeceras `List-Unsubscribe`, `List-Id`,
`Precedence: bulk` o promociones con texto de baja) cuenta, en la ventana
analizada (90 días por defecto):

| Métrica | Cómo se obtiene |
|---|---|
| Abierto | el mensaje ya no tiene la etiqueta `UNREAD` |
| Borrado sin abrir | está en `TRASH` y sigue `UNREAD` |
| Spam | está en `SPAM` |
| Archivado sin leer | sin `INBOX`, `TRASH` ni `SPAM`, y `UNREAD` |

Reglas (en orden):

| Condición | Acción |
|---|---|
| Remitente protegido (`--protect`) o correo transaccional (recibos, códigos, facturas, alertas) | **Conservar** |
| Menos de 3 correos | **Revisar** a mano |
| Algún mensaje marcado como spam | **Baja + bloqueo** (filtro a papelera) |
| ≥ 60 % borrados sin abrir, con ≥ 5 correos | **Baja + bloqueo** |
| Abres menos del 20 % | **Baja** |
| Abres entre 20 % y 50 % | **Archivar** (filtro que salta la bandeja + etiqueta `Newsletters`) |
| Abres el 50 % o más | **Conservar** |

Aviso: Gmail vacía la papelera a los 30 días, así que los borrados de antes no
se pueden contar y la tasa real de borrado es mayor que la mostrada.

Con `--ai`, Claude (`claude-opus-5`) revisa cada recomendación para evitar dar
de baja correo transaccional o de seguridad y redacta un resumen. Es opcional;
sin API key el agente funciona solo con las reglas.

## Instalación

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

Credenciales de Google (una vez):

1. En [Google Cloud Console](https://console.cloud.google.com/) crea un proyecto,
   activa la **Gmail API** y crea un **OAuth client ID** de tipo *Desktop app*.
2. Descarga el JSON y guárdalo como `credentials.json` en la raíz del repo
   (o apunta a él con `GMAIL_CREDENTIALS_FILE`).
3. La primera ejecución abre el navegador para autorizar. El escaneo pide solo
   permiso de lectura; `apply` pide permisos de modificación, filtros y envío
   (para las bajas por `mailto:`). Los tokens se guardan en `token_read.json` y
   `token_write.json` (ignorados por git).

Para `--ai`, exporta `ANTHROPIC_API_KEY` (o usa un perfil de `ant auth login`).

## Uso

```bash
# 1. Analizar (solo lectura). Genera output/report.md, report.json y plan.json
gmail-subs scan --days 90
gmail-subs scan --days 180 --ai --protect mibanco.com,alerts@github.com

# 2. Revisar el plan y ejecutarlo (pregunta qué acciones aprobar)
gmail-subs apply
gmail-subs apply --dry-run       # muestra qué haría sin tocar nada
gmail-subs apply --yes           # aprueba todo

# Todo en uno
gmail-subs run --days 90 --ai
```

También puedes editar `output/plan.json` a mano y poner `"approved": true` solo
en las entradas que quieras ejecutar.

### Qué hace cada acción

| Acción | Pasos que ejecuta |
|---|---|
| Baja + bloqueo | Baja automática (POST *one-click* RFC 8058, enlace HTTPS o `mailto:`), filtro `from:` → papelera, y mueve a papelera lo que queda |
| Baja | Baja automática, filtro `from:` → saltar bandeja + etiqueta `Newsletters/Baja pendiente`, archiva lo existente |
| Archivar | Filtro `from:` → saltar bandeja + etiqueta `Newsletters`, archiva lo que sigue en bandeja |

Si un remitente no tiene cabecera `List-Unsubscribe`, el plan lo indica y solo
aplica el filtro; la baja hay que hacerla desde el propio correo.

## Usarlo desde Claude Code con el conector de Gmail

El repo incluye la skill `.claude/skills/gmail-subscriptions/SKILL.md`. Con el
conector Gmail autorizado en claude.ai, pide en una sesión de Claude Code
«revisa mis suscripciones de Gmail» y el agente hará el análisis con las
herramientas del conector, mostrará la lista y esperará tu aprobación antes de
actuar. El conector no puede crear filtros ni enviar peticiones HTTP de baja;
para eso usa el CLI.

## Estructura

```
gmail_subscription_agent/
  gmail_client.py   OAuth + API de Gmail (lectura por lotes, filtros, etiquetas, envío)
  detector.py       ¿es newsletter? ¿es transaccional? clave de agrupación
  analyzer.py       estadísticas por remitente y reglas de recomendación
  planner.py        plan de acciones (JSON) pendiente de aprobación
  executor.py       ejecuta el plan aprobado
  ai.py             revisión opcional con Claude (salida estructurada)
  report.py         informe Markdown/JSON
  __main__.py       CLI: scan / apply / run
tests/              pruebas unitarias (pytest) de la lógica sin red
```

```bash
pytest
```
