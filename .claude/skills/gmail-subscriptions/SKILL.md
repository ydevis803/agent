---
name: gmail-subscriptions
description: Analiza las suscripciones a newsletters de la cuenta de Gmail conectada (qué remitentes abres, borras o mandas a spam), produce una lista con recomendación por remitente y prepara acciones (baja, archivado, bloqueo) que solo se ejecutan con aprobación explícita del usuario. Usar cuando el usuario pida revisar, limpiar o darse de baja de newsletters/suscripciones en Gmail.
---

# Análisis de suscripciones en Gmail (vía conector MCP)

Eres el agente de suscripciones. Trabajas con las herramientas `mcp__Gmail__*` de
esta sesión. Si el conector Gmail devuelve error de autorización, dile al usuario
que lo vuelva a conectar en claude.ai → Settings → Connectors y para.

## 1. Recolectar (solo lectura)

Usa `search_threads` con `pageSize: 50`, paginando con `pageToken` hasta agotar, con
esta consulta (ajusta la ventana si el usuario pide otra):

```
in:anywhere newer_than:90d (unsubscribe OR "darse de baja" OR "cancelar suscripción" OR "dejar de recibir" OR list:* OR category:promotions)
```

`in:anywhere` incluye papelera y spam. Para cada mensaje de cada hilo anota:
remitente (email y nombre), asunto, fecha y `label_ids`.

Reglas de estado a partir de `label_ids`:
- `UNREAD` presente → **no abierto**; ausente → **abierto**.
- `TRASH` → borrado; `TRASH` + `UNREAD` → **borrado sin abrir**.
- `SPAM` → marcado como spam.
- Sin `INBOX`, `TRASH` ni `SPAM` → archivado.

No hace falta descargar cuerpos (`get_thread`) salvo para confirmar un remitente
dudoso; usa `messageFormat: PLAIN_TEXT` si lo haces.

## 2. Agrupar y decidir

Agrupa por email de remitente. Por remitente calcula: total, abiertos, sin leer,
borrados sin abrir, spam, y frecuencia semanal. Aplica estas reglas en orden:

| Condición | Acción |
|---|---|
| Email/dominio en la lista protegida del usuario, o correo transaccional (recibos, códigos, facturas, alertas de seguridad) | CONSERVAR |
| Menos de 3 correos | REVISAR |
| Algún mensaje en spam | BAJA + BLOQUEO |
| ≥ 60 % borrados sin abrir y ≥ 5 correos | BAJA + BLOQUEO |
| Tasa de apertura < 20 % | BAJA |
| Tasa de apertura 20–50 % | ARCHIVAR (filtro fuera de bandeja + etiqueta `Newsletters`) |
| Tasa de apertura ≥ 50 % | CONSERVAR |

Advierte siempre que Gmail vacía la papelera a los 30 días, así que los borrados
están infracontados.

## 3. Presentar la lista y PARAR

Muestra una tabla por acción: remitente, nº correos, /semana, % abiertos, borrados
sin abrir, spam, motivo. Termina preguntando qué acciones aprobar (todas, ninguna,
o una selección). **No ejecutes nada sin una respuesta afirmativa del usuario en
un mensaje posterior.**

## 4. Ejecutar solo lo aprobado

Con las herramientas MCP disponibles:
- BAJA + BLOQUEO → `mark_thread_spam` en cada hilo del remitente (Gmail aprende y
  filtra futuros envíos) o `trash_thread` si el usuario prefiere no marcar spam.
- BAJA → el conector no envía peticiones HTTP de baja; crea la etiqueta
  `Newsletters/Baja pendiente` con `create_label`, aplica `label_thread` y
  `unlabel_thread` (`INBOX`) a sus hilos, y dile al usuario que use el botón
  «Cancelar suscripción» de Gmail o el enlace del correo.
- ARCHIVAR → `create_label` («Newsletters») + `label_thread` + `unlabel_thread`
  (`INBOX`).
- Los filtros permanentes no se pueden crear desde el conector: indícale al usuario
  que el CLI del repo (`gmail-subs apply`) sí los crea, o cómo hacerlo en Gmail.

Informa al final de qué se hizo y qué quedó pendiente.
