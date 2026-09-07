"""Detección de newsletters/suscripciones a partir de cabeceras y etiquetas."""

from __future__ import annotations

import re
from email.utils import parseaddr

from .models import Message

_UNSUB_WORDS = re.compile(
    r"unsubscribe|darse de baja|darte de baja|cancelar (la )?suscripci[oó]n|"
    r"dejar de recibir|gestionar (tus )?preferencias|manage preferences|opt[- ]?out",
    re.IGNORECASE,
)

# Remitentes que suelen ser transaccionales aunque lleven List-Unsubscribe.
_TRANSACTIONAL_LOCALPARTS = {
    "no-reply", "noreply", "no_reply", "notifications", "notification", "alerts",
    "alert", "security", "billing", "receipts", "receipt", "orders", "order",
    "invoice", "support", "account", "accounts", "verify", "verification",
}
_TRANSACTIONAL_SUBJECT = re.compile(
    r"\b(recibo|receipt|factura|invoice|pedido|order|c[oó]digo|code|verif|"
    r"password|contrase[nñ]a|2fa|seguridad|security alert|confirm|payment|pago)\b",
    re.IGNORECASE,
)


def parse_sender(from_header: str) -> tuple[str, str]:
    """Devuelve (email, nombre) a partir de la cabecera From."""
    name, email = parseaddr(from_header or "")
    email = (email or "").strip().lower()
    name = (name or "").strip().strip('"') or email.split("@")[0]
    return email, name


def sender_key(msg: Message) -> str:
    """Clave de agrupación: List-Id si existe, si no el email del remitente."""
    if msg.list_id:
        m = re.search(r"<([^>]+)>", msg.list_id)
        return (m.group(1) if m else msg.list_id).strip().lower()
    return msg.sender_email


def is_newsletter(msg: Message) -> bool:
    """Heurística: ¿este mensaje pertenece a una suscripción?"""
    if msg.list_unsubscribe or msg.list_id:
        return True
    if (msg.precedence or "").lower() in {"bulk", "list"}:
        return True
    if "CATEGORY_PROMOTIONS" in msg.labels and _UNSUB_WORDS.search(msg.snippet or ""):
        return True
    return False


def looks_transactional(msg: Message) -> bool:
    """Correo de servicio (recibos, códigos, alertas) que no conviene dar de baja."""
    local = msg.sender_email.split("@")[0]
    if local in _TRANSACTIONAL_LOCALPARTS and not msg.list_id:
        if _TRANSACTIONAL_SUBJECT.search(msg.subject or ""):
            return True
    return bool(_TRANSACTIONAL_SUBJECT.search(msg.subject or "")) and "CATEGORY_UPDATES" in msg.labels


def parse_unsubscribe_targets(header: str | None) -> dict[str, str]:
    """Extrae {'https': url, 'mailto': dirección} de List-Unsubscribe."""
    targets: dict[str, str] = {}
    if not header:
        return targets
    for raw in re.findall(r"<([^>]+)>", header):
        raw = raw.strip()
        if raw.lower().startswith("https://") and "https" not in targets:
            targets["https"] = raw
        elif raw.lower().startswith("http://") and "http" not in targets:
            targets["http"] = raw
        elif raw.lower().startswith("mailto:") and "mailto" not in targets:
            targets["mailto"] = raw
    return targets
