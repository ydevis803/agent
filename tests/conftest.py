from datetime import datetime, timedelta, timezone

import pytest

from gmail_subscription_agent.models import Message


@pytest.fixture
def make_msg():
    """Fábrica de mensajes de prueba."""
    counter = {"n": 0}
    base = datetime(2026, 8, 1, tzinfo=timezone.utc)

    def _make(sender="news@shop.com", name="Shop", labels=None, unsubscribe=True,
              subject="Ofertas de la semana", days_offset=None, **kw):
        counter["n"] += 1
        offset = counter["n"] if days_offset is None else days_offset
        return Message(
            id=f"m{counter['n']}", thread_id=f"t{counter['n']}",
            sender_email=sender, sender_name=name, subject=subject,
            date=base + timedelta(days=offset),
            labels=set(labels or {"INBOX", "UNREAD"}),
            list_unsubscribe="<https://shop.com/u?x=1>, <mailto:u@shop.com?subject=unsubscribe>"
            if unsubscribe else None,
            **kw,
        )

    return _make
