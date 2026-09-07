from gmail_subscription_agent.detector import (
    is_newsletter, looks_transactional, parse_sender, parse_unsubscribe_targets, sender_key)


def test_parse_sender_handles_display_name():
    assert parse_sender('"La Tienda" <News@Shop.com>') == ("news@shop.com", "La Tienda")
    assert parse_sender("bare@x.com") == ("bare@x.com", "bare")


def test_is_newsletter_by_header_and_by_promo_snippet(make_msg):
    assert is_newsletter(make_msg())
    assert not is_newsletter(make_msg(unsubscribe=False))
    promo = make_msg(unsubscribe=False, labels={"INBOX", "CATEGORY_PROMOTIONS"},
                     snippet="Si no quieres recibir más correos puedes darte de baja aquí")
    assert is_newsletter(promo)
    assert is_newsletter(make_msg(unsubscribe=False, precedence="bulk"))


def test_sender_key_prefers_list_id(make_msg):
    m = make_msg(list_id="Boletín <weekly.list.shop.com>")
    assert sender_key(m) == "weekly.list.shop.com"
    assert sender_key(make_msg()) == "news@shop.com"


def test_parse_unsubscribe_targets():
    t = parse_unsubscribe_targets("<mailto:u@x.com?subject=unsub>, <https://x.com/u/1>")
    assert t == {"mailto": "mailto:u@x.com?subject=unsub", "https": "https://x.com/u/1"}
    assert parse_unsubscribe_targets(None) == {}


def test_looks_transactional(make_msg):
    m = make_msg(sender="no-reply@bank.com", subject="Tu código de verificación", unsubscribe=False)
    assert looks_transactional(m)
    assert not looks_transactional(make_msg(subject="Ofertas de verano"))
