"""Agrega mensajes por remitente y calcula el nivel de interacción."""

from __future__ import annotations

from collections import defaultdict

from .detector import is_newsletter, looks_transactional, sender_key
from .models import Action, Message, Recommendation, SenderStats

MIN_MESSAGES_FOR_DECISION = 3


def aggregate(messages: list[Message]) -> dict[str, SenderStats]:
    """Construye SenderStats por remitente a partir de los mensajes detectados."""
    groups: dict[str, list[Message]] = defaultdict(list)
    for msg in messages:
        if is_newsletter(msg):
            groups[sender_key(msg)].append(msg)

    result: dict[str, SenderStats] = {}
    for key, msgs in groups.items():
        msgs.sort(key=lambda m: m.date)
        latest = msgs[-1]
        stats = SenderStats(
            key=key,
            sender_email=latest.sender_email,
            sender_name=latest.sender_name,
            domain=latest.sender_email.split("@")[-1],
            first_seen=msgs[0].date,
            last_seen=latest.date,
        )
        for m in msgs:
            stats.total += 1
            stats.message_ids.append(m.id)
            if m.thread_id not in stats.thread_ids:
                stats.thread_ids.append(m.thread_id)
            if m.is_opened:
                stats.opened += 1
            else:
                stats.unread += 1
            if m.in_trash:
                stats.trashed += 1
                if m.is_unread:
                    stats.trashed_unread += 1
            elif m.in_spam:
                stats.spam += 1
            elif m.is_archived and m.is_unread:
                stats.archived_unread += 1
            elif m.in_inbox and m.is_unread:
                stats.inbox_unread += 1
            if m.subject and len(stats.subjects) < 5 and m.subject not in stats.subjects:
                stats.subjects.append(m.subject)
            if m.list_unsubscribe:
                stats.list_unsubscribe = m.list_unsubscribe
                stats.list_unsubscribe_post = m.list_unsubscribe_post
        result[key] = stats
    return result


def recommend(stats: SenderStats, protected: set[str] | None = None,
              sample: Message | None = None) -> Recommendation:
    """Aplica las reglas de decisión a un remitente."""
    protected = protected or set()
    if stats.sender_email in protected or stats.domain in protected:
        return Recommendation(stats, Action.KEEP, "Remitente protegido en la configuración.", 1.0)

    if sample is not None and looks_transactional(sample):
        return Recommendation(stats, Action.KEEP,
                              "Parece correo transaccional (recibos, códigos, alertas).", 0.6,
                              category="transactional")

    if stats.total < MIN_MESSAGES_FOR_DECISION:
        return Recommendation(
            stats, Action.REVIEW,
            f"Solo {stats.total} mensaje(s) en el periodo: pocos datos para decidir.", 0.3)

    pct = lambda x: f"{round(x * 100)}%"  # noqa: E731

    if stats.spam > 0:
        return Recommendation(
            stats, Action.UNSUBSCRIBE_AND_BLOCK,
            f"Has marcado {stats.spam} mensaje(s) como spam.", 0.95)

    if stats.delete_unread_rate >= 0.6 and stats.total >= 5:
        return Recommendation(
            stats, Action.UNSUBSCRIBE_AND_BLOCK,
            f"Borras sin abrir el {pct(stats.delete_unread_rate)} de sus correos "
            f"({stats.trashed_unread}/{stats.total}).", 0.9)

    if stats.open_rate < 0.2:
        return Recommendation(
            stats, Action.UNSUBSCRIBE,
            f"Solo abres el {pct(stats.open_rate)} ({stats.opened}/{stats.total}); "
            f"{stats.unread} sin leer.", 0.85)

    if stats.open_rate < 0.5:
        return Recommendation(
            stats, Action.ARCHIVE,
            f"Abres el {pct(stats.open_rate)}: vale la pena conservarla pero fuera de la bandeja.",
            0.7)

    return Recommendation(
        stats, Action.KEEP,
        f"Abres el {pct(stats.open_rate)} de sus correos ({stats.opened}/{stats.total}).", 0.8)


def analyze(messages: list[Message], protected: set[str] | None = None) -> list[Recommendation]:
    """Pipeline completo: agrupar, puntuar y ordenar por prioridad de acción."""
    by_id = {m.id: m for m in messages}
    stats_by_key = aggregate(messages)
    recs = []
    for stats in stats_by_key.values():
        sample = by_id.get(stats.message_ids[-1])
        recs.append(recommend(stats, protected, sample))

    priority = {
        Action.UNSUBSCRIBE_AND_BLOCK: 0,
        Action.UNSUBSCRIBE: 1,
        Action.ARCHIVE: 2,
        Action.REVIEW: 3,
        Action.KEEP: 4,
    }
    recs.sort(key=lambda r: (priority[r.action], -r.stats.total))
    return recs
