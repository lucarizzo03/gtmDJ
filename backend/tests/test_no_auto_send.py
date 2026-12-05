"""The core product promise: the agent drafts, only the DJ sends."""

import ast
from pathlib import Path

from sqlalchemy import select

from app.connectors.base import SyncResult
from app.models import Draft, DraftStatus
from app.services.sync import sync_account
from tests.conftest import NOW, add_account, auth, nmsg

AGENT_DIR = Path(__file__).resolve().parents[1] / "app" / "agent"
FORBIDDEN_MODULES = {"app.services.sending", "app.connectors.gmail", "app.connectors.instagram"}


def test_agent_package_never_imports_a_send_path():
    for path in AGENT_DIR.glob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert node.module not in FORBIDDEN_MODULES, f"{path.name} imports {node.module}"
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name not in FORBIDDEN_MODULES, f"{path.name} imports {alias.name}"
            elif isinstance(node, ast.Attribute):
                assert node.attr not in {"send", "send_draft"}, f"{path.name} references .{node.attr}"


def test_full_sync_and_agent_run_never_sends(db, cipher, llm, connectors):
    gmail = connectors["gmail"]
    gmail.sync_results.append(SyncResult(messages=[nmsg(1), nmsg(2, thread="t2",
                                                                 counterpart="v@club.com")],
                                         cursor="42"))
    acc = add_account(db, cipher)
    results = sync_account(db, acc, gmail, cipher, llm, NOW)
    assert len(results) == 2 and all(r.draft_id for r in results)
    assert gmail.sends == [] and connectors["instagram"].sends == []
    drafts = db.scalars(select(Draft)).all()
    assert {d.status for d in drafts} == {DraftStatus.PENDING}
    assert acc.sync_cursor == "42"


def test_webhook_driven_agent_run_never_sends(client, db, cipher, connectors, settings):
    import hashlib
    import hmac
    import json

    add_account(db, cipher, provider="instagram")
    body = json.dumps({"object": "instagram", "entry": [{"id": "17841400000000", "messaging": [
        {"sender": {"id": "999"}, "recipient": {"id": "17841400000000"},
         "timestamp": int(NOW.timestamp() * 1000), "message": {"mid": "mid.1", "text": "book?"}},
    ]}]}).encode()
    sig = "sha256=" + hmac.new(settings.instagram_app_secret.encode(), body,
                               hashlib.sha256).hexdigest()
    r = client.post("/webhooks/meta", content=body, headers={"X-Hub-Signature-256": sig})
    assert r.status_code == 200
    assert connectors["instagram"].sends == []
    drafts = client.get("/drafts", headers=auth()).json()
    assert len(drafts) == 1 and drafts[0]["status"] == "pending"
