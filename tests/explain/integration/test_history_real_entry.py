"""Coordinator only: synthetic structure records, no reply generation or network."""
import json

from spire_rsi.cli import main
from spire_rsi.explain.public import project
from spire_rsi.explain.records import digest


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _bundle(root):
    cases, teachers, index, refs = [], [], [], {}
    scenes = [
        ("EVENT", ["relic:NEOWS_TORMENT", "relic:DOWSING_ROD", "relic:POMANDER"],
         "CHOOSE_OPTION"),
        ("REST", ["option:SMITH", "option:HEAL"], "REST"),
        ("CARD_REWARD", ["card:STOKE", "card:DOMINATE", "card:BRAND", None],
         "PICK_OFFER_CARD"),
    ]
    for i, (scene, sources, verb) in enumerate(scenes):
        raw = {
            "case_id": f"test-case-{i}", "role": "IRONCLAD", "scene": scene,
            "act": 1, "floor": i + 1, "ascension": 10,
            "player": {"hp": 64, "max_hp": 80, "gold": 99, "status": "complete"},
            "deck": {"status": "complete", "total": 5,
                     "cards": [{"canonical_id": "card:STRIKE_IRONCLAD",
                                "quantity": 5, "upgrade": 0}]},
            "actions": [
                {"row": j, "verb": verb if src else "SKIP", "source": src,
                 "instance": f"offer-{j}" if src else None, "legal": True}
                for j, src in enumerate(sources)
            ],
        }
        case, rows = project(raw)
        keys = [rows[j] for j in range(len(rows))]
        cid = case["case_id"]
        cases.append(case)
        teachers.append({
            "schema": "ex.teacher/1", "case_id": cid, "layer": "advisor",
            "source": "historical_decision_v2", "top_confirmed": True,
            "ordered_keys": keys, "allowed_keys": keys, "banned": {},
            "forced_key": None, "top_key": keys[0],
            "scores": None, "score_type": "unavailable", "same_scale": False,
            "history_status": "unknown", "source_digest": digest({"case": cid}),
        })
        index.append({
            "case_id": cid, "alias": f"case-{i}", "priority": i, "purpose": "primary",
            "run_token": f"private-run-{i}", "session_token": f"private-session-{i}",
            "source_filename": f"run_secret_file_{i}.jsonl", "state_schema": "fixture",
            "missing": ["game_build_not_recorded"],
        })
        refs[cid] = {"schema": "ex.catalog_reference/1", "catalog_build": "0.115.0",
                     "applicability": "conditional", "reason": "unknown historical build",
                     "entries": [], "links": []}
    _write(root / "public/cases.json", cases)
    _write(root / "public/reference.json", refs)
    _write(root / "restricted/teachers.json", teachers)
    _write(root / "restricted/index.json", index)


def test_real_preflight_and_unapproved_run_are_local_only(tmp_path, capsys):
    history = tmp_path / "history"
    _bundle(history)
    cfg = tmp_path / "config.yaml"
    cfg.write_text(json.dumps({"llm": {
        "provider": "openai-compatible", "model": "test-model",
        "base_url": "https://example.invalid/v1", "reasoning_effort": "xhigh",
        "max_tokens": 8192, "timeout_seconds": 180,
    }}), encoding="utf-8")
    out = tmp_path / "preflight"
    rc = main(["explain", "real-preflight", "--history-dir", str(history), "--config",
               str(cfg), "--output-dir", str(out), "--retries", "1"])
    assert rc == 0
    info = json.loads(capsys.readouterr().out)
    assert info["logical_turns"] == 12 and info["max_requests"] == 24
    assert info["real_requests"] == 0 and info["cost_envelope"] is None
    plan_path = out / "restricted/wire-plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf8"))
    assert plan["provider"]["endpoint"] == "https://example.invalid/v1/chat/completions"
    for request in plan["requests"]:
        assert "endpoint" not in request["body"]
        assert "private-run-" not in json.dumps(request["body"])
        assert "private-session-" not in json.dumps(request["body"])
    assert all(x["audit"]["status"] == "pass" for x in plan["arm_diffs"])
    approval = tmp_path / "approval.json"
    _write(approval, {})
    live = tmp_path / "live"
    assert main(["explain", "real-run", "--plan", str(plan_path), "--approval",
                 str(approval), "--config", str(cfg), "--output-dir", str(live)]) == 2
    assert not live.exists()
