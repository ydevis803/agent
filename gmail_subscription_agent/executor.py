"""Ejecuta el plan aprobado contra Gmail (baja, filtros, papelera, spam)."""

from __future__ import annotations

import urllib.parse
import urllib.request
from dataclasses import dataclass

from .detector import parse_unsubscribe_targets
from .gmail_client import GmailClient
from .models import Action, PlannedAction
from .planner import NEWSLETTER_LABEL


@dataclass
class ExecutionResult:
    sender_email: str
    action: Action
    ok: bool
    details: list[str]


def _http_unsubscribe(url: str, one_click: bool) -> str:
    """Baja por HTTP. Con RFC 8058 se hace POST; si no, GET al enlace."""
    if one_click:
        data = b"List-Unsubscribe=One-Click"
        req = urllib.request.Request(url, data=data, method="POST", headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "gmail-subscription-agent/0.1"})
    else:
        req = urllib.request.Request(url, method="GET", headers={
            "User-Agent": "gmail-subscription-agent/0.1"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return f"HTTP {resp.status} {'POST' if one_click else 'GET'} {url}"


def _mailto_unsubscribe(client: GmailClient, mailto: str) -> str:
    parsed = urllib.parse.urlparse(mailto)
    to = parsed.path
    params = urllib.parse.parse_qs(parsed.query)
    subject = params.get("subject", ["unsubscribe"])[0]
    body = params.get("body", ["unsubscribe"])[0]
    mid = client.send_plain(to, subject, body)
    return f"Correo de baja enviado a {to} (id {mid})"


def unsubscribe(client: GmailClient, item: PlannedAction) -> str | None:
    targets = parse_unsubscribe_targets(item.list_unsubscribe)
    one_click = bool(item.list_unsubscribe_post) and "https" in targets
    if "https" in targets:
        return _http_unsubscribe(targets["https"], one_click)
    if "mailto" in targets:
        return _mailto_unsubscribe(client, targets["mailto"])
    if "http" in targets:
        return _http_unsubscribe(targets["http"], False)
    return None


def execute(client: GmailClient, plan: list[PlannedAction], dry_run: bool = False,
            log=print) -> list[ExecutionResult]:
    results: list[ExecutionResult] = []
    for item in plan:
        if not item.approved:
            continue
        details: list[str] = []
        ok = True
        try:
            if dry_run:
                details.extend(f"[dry-run] {s}" for s in item.steps)
            elif item.action == Action.UNSUBSCRIBE_AND_BLOCK:
                out = unsubscribe(client, item)
                details.append(out or "Sin List-Unsubscribe: no se pudo dar de baja automáticamente")
                fid = client.create_filter(item.sender_email, add_labels=["TRASH"])
                details.append(f"Filtro a papelera creado ({fid})")
                client.trash_messages(item.message_ids)
                details.append(f"{len(item.message_ids)} mensajes movidos a papelera")
            elif item.action == Action.UNSUBSCRIBE:
                out = unsubscribe(client, item)
                details.append(out or "Sin List-Unsubscribe: date de baja a mano desde el correo")
                label = client.get_or_create_label(f"{NEWSLETTER_LABEL}/Baja pendiente")
                fid = client.create_filter(item.sender_email, add_labels=[label],
                                           remove_labels=["INBOX"])
                details.append(f"Filtro creado ({fid}): saltar bandeja + etiqueta")
                client.batch_modify(item.message_ids, add=[label], remove=["INBOX"])
                details.append(f"{len(item.message_ids)} mensajes archivados y etiquetados")
            elif item.action == Action.ARCHIVE:
                label = client.get_or_create_label(NEWSLETTER_LABEL)
                fid = client.create_filter(item.sender_email, add_labels=[label],
                                           remove_labels=["INBOX"])
                details.append(f"Filtro creado ({fid}): saltar bandeja + etiqueta")
                client.batch_modify(item.message_ids, add=[label], remove=["INBOX"])
                details.append(f"{len(item.message_ids)} mensajes archivados y etiquetados")
            else:
                details.append("Sin acción automática para este tipo")
        except Exception as exc:  # noqa: BLE001 - queremos seguir con el resto del plan
            ok = False
            details.append(f"ERROR: {exc}")
        res = ExecutionResult(item.sender_email, item.action, ok, details)
        results.append(res)
        log(f"{'✔' if ok else '✘'} {item.sender_name} <{item.sender_email}> → {item.action.value}")
        for d in details:
            log(f"    {d}")
    return results
