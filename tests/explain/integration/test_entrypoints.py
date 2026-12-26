"""Cross-owner EX contract and main CLI isolation."""
from __future__ import annotations

import json
import subprocess
import sys

from spire_rsi.cli import _build_parser, main
from spire_rsi.explain.audit import compare
from spire_rsi.explain.blind import make_question, seal_prediction
from spire_rsi.explain.commands import _t4
from spire_rsi.explain.metrics import score
from spire_rsi.explain.records import loads, validate


def test_t4_cross_owner(capsys):
    case, teacher = _t4()
    validate("case", case)
    validate("teacher", teacher)
    result = compare(case, teacher)
    assert result["status"] == "pass"
    assert result["top_key"] == teacher["top_key"]
    assert result["margin"] == 1.2
    assert "两张都排在跳过后面" in result["text"]
    assert "1.5" in result["text"]
    reordered = dict(case, actions=list(reversed(case["actions"])))
    again = compare(reordered, teacher)
    assert again["text"] == result["text"]
    visible = result["answer_context"]
    assert all("score" not in key for row in visible["comparisons"] for key in row)
    assert main(["explain", "audit", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["top_key"] == teacher["top_key"]


def test_blind_public_and_locked_prediction(tmp_path):
    case, teacher = _t4()
    question, mapping = make_question(case, "integration-nonce")
    visible = json.dumps(question, ensure_ascii=False)
    for k in teacher["allowed_keys"]:
        assert k not in visible
    assert "ordered_keys" not in visible and "top_key" not in visible
    assert "scores" not in visible and "by_id" not in visible
    sid = next(sid for sid, key in mapping["by_id"].items() if key == teacher["top_key"])
    sealed = seal_prediction(
        question, {"ordered_prediction": [sid], "tie_keys": [sid]}, tmp_path / "sealed.json"
    )
    assert sealed["valid"]
    assert loads((tmp_path / "sealed.json").read_text(encoding="utf-8")) == sealed
    bogus = seal_prediction(question, {"ordered_prediction": ["not_a_visible_id"]})
    assert not bogus["valid"]
    hit = score(sealed, teacher, mapping, {"skip_keys": [teacher["top_key"]]})
    assert (hit["margin"], hit["regret"], hit["strict_hit"]) == (1.2, 0.0, 1)
    a_sid = next(sid for sid, key in mapping["by_id"].items()
                 if teacher["scores"][key] == -1.2)
    miss = seal_prediction(question, {"ordered_prediction": [a_sid], "tie_keys": [a_sid]})
    miss_result = score(miss, teacher, mapping)
    assert (miss_result["margin"], miss_result["regret"], miss_result["strict_hit"]) == (
        1.2, 1.2, 0
    )
    invalid = score(bogus, teacher, mapping)
    assert invalid["strict_hit"] == 0 and invalid["regret"] is None


def test_legacy_cli_parsing_and_lazy_import():
    parser = _build_parser()
    llm = parser.parse_args(["llm-eval"])
    assert llm.command == "llm-eval" and llm.seed == 11 and llm.ascension is None
    assert llm.action_format == "json"
    assert parser.parse_args(["llm-eval", "--action-format", "legacy-text"]).action_format == (
        "legacy-text"
    )
    net = parser.parse_args(["spirenet-eval"])
    assert net.device == "cpu" and not net.ux_guard
    proc = subprocess.run(
        [
            sys.executable, "-c",
            "import sys; from spire_rsi.cli import main; main(['--version']); "
            "assert not any(k.startswith('spire_rsi.explain') for k in sys.modules)",
        ],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "0.1.0"
