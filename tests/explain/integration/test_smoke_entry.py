"""Registered EX-S CLI uses an offline provider and writes its original responses."""
import json

from spire_rsi.cli import main


def test_registered_smoke_is_offline_and_preserves_complete_records(tmp_path, capsys):
    out = tmp_path / "run"
    assert main(["explain", "smoke", "--output-dir", str(out)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["source"] == "fixture" and result["real_effect_status"] == "blocked"
    assert result["completed_turns"] == result["planned_turns"] == 12
    assert result["fixture_request_count"] == 12 and result["real_request_count"] == 0
    assert result["actual_spend"] == 0
    answers = [json.loads(line) for line in (
        out / "reports/answers.jsonl"
    ).read_text(encoding="utf-8").splitlines()]
    assert len(answers) == 12
    assert all(answer["text"] for answer in answers)
    for item in answers:
        assert item["response_source"] == "fixture"
        assert not item["knowledge"] if item["arm"] == "EX0" else bool(item["knowledge"])
    assert (out / "restricted/requests.jsonl").is_file()
    assert (out / "reports/transcript.md").is_file()
    assert all(c["deterministic_gate"] == "pass" for c in result["l1"])
