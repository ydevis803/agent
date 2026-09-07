"""Convierte recomendaciones en un plan de acciones concretas y revisable."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from .detector import parse_unsubscribe_targets
from .models import Action, PlannedAction, Recommendation

NEWSLETTER_LABEL = "Newsletters"


def _steps_for(rec: Recommendation) -> list[str]:
    s = rec.stats
    targets = parse_unsubscribe_targets(s.list_unsubscribe)
    unsub_step = None
    if s.list_unsubscribe_post and "https" in targets:
        unsub_step = f"Baja en un clic (POST RFC 8058) a {targets['https']}"
    elif "https" in targets or "http" in targets:
        unsub_step = f"Baja vía enlace {targets.get('https') or targets.get('http')}"
    elif "mailto" in targets:
        unsub_step = f"Baja enviando correo a {targets['mailto']}"

    if rec.action == Action.UNSUBSCRIBE_AND_BLOCK:
        steps = [unsub_step or "Sin cabecera List-Unsubscribe: solo bloquear"]
        steps.append(f"Crear filtro: from:{s.sender_email} → papelera")
        steps.append(f"Mover a papelera los {s.total - s.trashed - s.spam} mensajes que quedan")
        return steps
    if rec.action == Action.UNSUBSCRIBE:
        steps = [unsub_step or "Sin cabecera List-Unsubscribe: darse de baja a mano desde el correo"]
        steps.append(f"Crear filtro: from:{s.sender_email} → saltar bandeja + etiqueta "
                     f"'{NEWSLETTER_LABEL}/Baja pendiente'")
        return steps
    if rec.action == Action.ARCHIVE:
        return [f"Crear filtro: from:{s.sender_email} → saltar bandeja + etiqueta '{NEWSLETTER_LABEL}'",
                f"Archivar los {s.inbox_unread} mensajes sin leer que siguen en la bandeja"]
    return []


def build_plan(recs: list[Recommendation], include_review: bool = False) -> list[PlannedAction]:
    plan: list[PlannedAction] = []
    for rec in recs:
        if rec.action == Action.KEEP:
            continue
        if rec.action == Action.REVIEW and not include_review:
            continue
        s = rec.stats
        plan.append(PlannedAction(
            sender_email=s.sender_email,
            sender_name=s.sender_name,
            action=rec.action,
            reason=rec.reason + (f" IA: {rec.ai_note}" if rec.ai_note else ""),
            steps=_steps_for(rec),
            list_unsubscribe=s.list_unsubscribe,
            list_unsubscribe_post=s.list_unsubscribe_post,
            message_ids=list(s.message_ids),
            thread_ids=list(s.thread_ids),
        ))
    return plan


def save_plan(plan: list[PlannedAction], path: Path) -> None:
    data = [{**asdict(p), "action": p.action.value} for p in plan]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_plan(path: Path) -> list[PlannedAction]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [PlannedAction(**{**d, "action": Action(d["action"])}) for d in data]
