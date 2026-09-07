"""Paso opcional con Claude: revisa cada recomendación y redacta un resumen.

Requiere ANTHROPIC_API_KEY (o un perfil de `ant auth login`). Si no hay
credenciales, el agente funciona igual con las reglas heurísticas.
"""

from __future__ import annotations

import json

import anthropic

from .models import Action, Recommendation

MODEL = "claude-opus-5"

_SYSTEM = """Eres un asistente que ayuda a limpiar suscripciones de correo en Gmail.
Recibes, por remitente, estadísticas de interacción (cuántos correos llegaron, cuántos se
abrieron, cuántos se borraron sin abrir, cuántos se marcaron como spam) y una acción
propuesta por reglas. Tu trabajo:
1. Clasificar el remitente: newsletter, promocional, transaccional (recibos, códigos,
   avisos de seguridad, facturas), social o desconocido.
2. Confirmar o corregir la acción. Nunca propongas dar de baja o bloquear correo
   transaccional o de seguridad, aunque el usuario no lo abra.
3. Dar una razón breve en español (máx. 20 palabras).
Responde solo con el JSON pedido."""

_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "senders": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string"},
                    "category": {"type": "string",
                                 "enum": ["newsletter", "promotional", "transactional",
                                          "social", "unknown"]},
                    "action": {"type": "string",
                               "enum": [a.value for a in Action]},
                    "reason": {"type": "string"},
                },
                "required": ["key", "category", "action", "reason"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["summary", "senders"],
    "additionalProperties": False,
}


def _payload(recs: list[Recommendation]) -> list[dict]:
    rows = []
    for r in recs:
        s = r.stats
        rows.append({
            "key": s.key, "sender": f"{s.sender_name} <{s.sender_email}>",
            "total": s.total, "opened": s.opened, "trashed_unread": s.trashed_unread,
            "spam": s.spam, "archived_unread": s.archived_unread,
            "per_week": s.per_week, "subjects": s.subjects,
            "rule_action": r.action.value, "rule_reason": r.reason,
        })
    return rows


def review_with_claude(recs: list[Recommendation], client: anthropic.Anthropic | None = None,
                       ) -> str:
    """Anota las recomendaciones in situ y devuelve el resumen en prosa."""
    if not recs:
        return "No hay suscripciones que revisar."
    client = client or anthropic.Anthropic()
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        thinking={"type": "adaptive"},
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": _SCHEMA}},
        system=_SYSTEM,
        messages=[{"role": "user", "content": json.dumps(_payload(recs), ensure_ascii=False)}],
    )
    if response.stop_reason == "refusal":
        return "Claude no pudo revisar las recomendaciones (respuesta rechazada)."
    text = next(b.text for b in response.content if b.type == "text")
    data = json.loads(text)
    by_key = {r.stats.key: r for r in recs}
    for row in data["senders"]:
        rec = by_key.get(row["key"])
        if not rec:
            continue
        rec.category = row["category"]
        rec.ai_note = row["reason"]
        new_action = Action(row["action"])
        if new_action != rec.action:
            rec.ai_note = f"{row['reason']} (reglas proponían {rec.action.value})"
            rec.action = new_action
    return data["summary"]
