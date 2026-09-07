from gmail_subscription_agent.analyzer import aggregate, analyze, recommend
from gmail_subscription_agent.models import Action


def _batch(make_msg, n, **kw):
    return [make_msg(**kw) for _ in range(n)]


def test_aggregate_counts_states(make_msg):
    msgs = [
        make_msg(labels={"INBOX"}),                       # abierto
        make_msg(labels={"INBOX", "UNREAD"}),             # sin leer en bandeja
        make_msg(labels={"TRASH", "UNREAD"}),             # borrado sin abrir
        make_msg(labels={"TRASH"}),                       # leído y borrado
        make_msg(labels={"SPAM", "UNREAD"}),              # spam
        make_msg(labels={"UNREAD"}),                      # archivado sin leer
        make_msg(sender="other@x.com", unsubscribe=False),  # no es newsletter
    ]
    stats = aggregate(msgs)
    assert set(stats) == {"news@shop.com"}
    s = stats["news@shop.com"]
    assert (s.total, s.opened, s.unread) == (6, 2, 4)
    assert (s.trashed, s.trashed_unread, s.spam) == (2, 1, 1)
    assert (s.archived_unread, s.inbox_unread) == (1, 1)
    assert s.has_unsubscribe
    assert s.per_week > 0


def test_recommend_rules(make_msg):
    # 8 mensajes, todos borrados sin abrir → baja + bloqueo
    s = aggregate(_batch(make_msg, 8, labels={"TRASH", "UNREAD"}))["news@shop.com"]
    assert recommend(s).action == Action.UNSUBSCRIBE_AND_BLOCK

    # 1 spam → baja + bloqueo
    s = aggregate(_batch(make_msg, 3) + [make_msg(labels={"SPAM"})])["news@shop.com"]
    assert recommend(s).action == Action.UNSUBSCRIBE_AND_BLOCK

    # 10 mensajes, 1 abierto → baja
    s = aggregate(_batch(make_msg, 9) + [make_msg(labels={"INBOX"})])["news@shop.com"]
    r = recommend(s)
    assert r.action == Action.UNSUBSCRIBE and "10%" in r.reason

    # 10 mensajes, 4 abiertos → archivar
    s = aggregate(_batch(make_msg, 6) + _batch(make_msg, 4, labels={"INBOX"}))["news@shop.com"]
    assert recommend(s).action == Action.ARCHIVE

    # 10 mensajes, 8 abiertos → conservar
    s = aggregate(_batch(make_msg, 2) + _batch(make_msg, 8, labels={"INBOX"}))["news@shop.com"]
    assert recommend(s).action == Action.KEEP

    # 2 mensajes → revisar
    s = aggregate(_batch(make_msg, 2))["news@shop.com"]
    assert recommend(s).action == Action.REVIEW


def test_protected_and_transactional_are_kept(make_msg):
    msgs = _batch(make_msg, 5, labels={"TRASH", "UNREAD"})
    s = aggregate(msgs)["news@shop.com"]
    assert recommend(s, protected={"shop.com"}).action == Action.KEEP
    tx = make_msg(sender="no-reply@bank.com", subject="Tu factura de agosto",
                  labels={"TRASH", "UNREAD"})
    s2 = aggregate([tx] * 5)["no-reply@bank.com"]
    r = recommend(s2, sample=tx)
    assert r.action == Action.KEEP and r.category == "transactional"


def test_analyze_orders_by_priority(make_msg):
    msgs = (_batch(make_msg, 5, sender="keep@a.com", labels={"INBOX"})
            + _batch(make_msg, 5, sender="bye@b.com", labels={"TRASH", "UNREAD"})
            + _batch(make_msg, 5, sender="meh@c.com"))
    recs = analyze(msgs)
    assert [r.action for r in recs] == [Action.UNSUBSCRIBE_AND_BLOCK, Action.UNSUBSCRIBE, Action.KEEP]
