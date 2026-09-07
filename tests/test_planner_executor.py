from pathlib import Path

from gmail_subscription_agent.analyzer import analyze
from gmail_subscription_agent.executor import execute
from gmail_subscription_agent.models import Action
from gmail_subscription_agent.planner import build_plan, load_plan, save_plan


def test_plan_roundtrip_and_steps(make_msg, tmp_path: Path):
    msgs = ([make_msg(sender="bye@b.com", labels={"TRASH", "UNREAD"},
                      list_unsubscribe_post="List-Unsubscribe=One-Click") for _ in range(6)]
            + [make_msg(sender="keep@a.com", labels={"INBOX"}) for _ in range(4)]
            + [make_msg(sender="few@d.com") for _ in range(2)])
    recs = analyze(msgs)
    plan = build_plan(recs)
    assert [p.action for p in plan] == [Action.UNSUBSCRIBE_AND_BLOCK]
    assert "un clic" in plan[0].steps[0]
    assert "papelera" in plan[0].steps[1]
    assert not plan[0].approved

    assert len(build_plan(recs, include_review=True)) == 2

    path = tmp_path / "plan.json"
    save_plan(plan, path)
    loaded = load_plan(path)
    assert loaded[0].sender_email == "bye@b.com"
    assert loaded[0].action == Action.UNSUBSCRIBE_AND_BLOCK
    assert loaded[0].message_ids == plan[0].message_ids


def test_execute_dry_run_skips_unapproved(make_msg):
    msgs = [make_msg(sender="bye@b.com", labels={"TRASH", "UNREAD"}) for _ in range(6)]
    plan = build_plan(analyze(msgs))
    logs = []
    assert execute(None, plan, dry_run=True, log=logs.append) == []
    plan[0].approved = True
    results = execute(None, plan, dry_run=True, log=logs.append)
    assert results[0].ok and all(d.startswith("[dry-run]") for d in results[0].details)
    assert "bye@b.com" in logs[0]
