"""Genera el informe en Markdown y JSON."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .models import Action, Recommendation

_TITLES = {
    Action.UNSUBSCRIBE_AND_BLOCK: "🚫 Dar de baja y bloquear (las borras o marcas como spam)",
    Action.UNSUBSCRIBE: "✂️ Dar de baja (casi nunca las abres)",
    Action.ARCHIVE: "📥 Sacar de la bandeja y etiquetar (las abres a veces)",
    Action.REVIEW: "❔ Revisar a mano (pocos datos)",
    Action.KEEP: "✅ Conservar (las lees)",
}

_ORDER = [Action.UNSUBSCRIBE_AND_BLOCK, Action.UNSUBSCRIBE, Action.ARCHIVE,
          Action.REVIEW, Action.KEEP]


def _pct(x: float) -> str:
    return f"{round(x * 100)}%"


def to_markdown(recs: list[Recommendation], days: int, account: str,
                ai_summary: str | None = None) -> str:
    lines = [f"# Suscripciones en {account}", "",
             f"Periodo analizado: últimos {days} días · generado {datetime.now():%Y-%m-%d %H:%M}", ""]
    total_msgs = sum(r.stats.total for r in recs)
    opened = sum(r.stats.opened for r in recs)
    lines += [f"**{len(recs)} remitentes**, **{total_msgs} correos**, "
              f"abiertos **{_pct(opened / total_msgs) if total_msgs else '0%'}**.", ""]
    if ai_summary:
        lines += ["## Resumen de Claude", "", ai_summary, ""]
    lines += ["> Gmail vacía la papelera a los 30 días: los borrados anteriores no se pueden "
              "contar, así que la tasa real de borrado suele ser mayor que la mostrada.", ""]

    for action in _ORDER:
        group = [r for r in recs if r.action == action]
        if not group:
            continue
        lines += [f"## {_TITLES[action]} · {len(group)}", "",
                  "| Remitente | Correos | /semana | Abiertos | Borrados sin abrir | Spam | Baja auto | Motivo |",
                  "|---|---:|---:|---:|---:|---:|:-:|---|"]
        for r in group:
            s = r.stats
            motivo = r.reason + (f" _IA: {r.ai_note}_" if r.ai_note else "")
            lines.append(
                f"| {s.sender_name} `<{s.sender_email}>` | {s.total} | {s.per_week} | "
                f"{_pct(s.open_rate)} | {s.trashed_unread} | {s.spam} | "
                f"{'sí' if s.has_unsubscribe else 'no'} | {motivo} |")
        lines.append("")
    return "\n".join(lines)


def to_json(recs: list[Recommendation]) -> str:
    rows = []
    for r in recs:
        s = r.stats
        rows.append({
            "key": s.key, "sender_email": s.sender_email, "sender_name": s.sender_name,
            "domain": s.domain, "total": s.total, "opened": s.opened, "unread": s.unread,
            "trashed": s.trashed, "trashed_unread": s.trashed_unread, "spam": s.spam,
            "archived_unread": s.archived_unread, "inbox_unread": s.inbox_unread,
            "open_rate": round(s.open_rate, 3), "per_week": s.per_week,
            "first_seen": s.first_seen.isoformat() if s.first_seen else None,
            "last_seen": s.last_seen.isoformat() if s.last_seen else None,
            "has_unsubscribe": s.has_unsubscribe, "subjects": s.subjects,
            "action": r.action.value, "reason": r.reason, "confidence": r.confidence,
            "category": r.category, "ai_note": r.ai_note,
        })
    return json.dumps(rows, ensure_ascii=False, indent=2)


def write_reports(recs: list[Recommendation], out_dir: Path, days: int, account: str,
                  ai_summary: str | None = None) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md = out_dir / "report.md"
    js = out_dir / "report.json"
    md.write_text(to_markdown(recs, days, account, ai_summary), encoding="utf-8")
    js.write_text(to_json(recs), encoding="utf-8")
    return md, js
