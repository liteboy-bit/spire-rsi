"""Existing branch records can be summarized without launching a game."""
import json

from spire_rsi.cli import main


def test_rollout_summary_distinguishes_act1_from_win(tmp_path, capsys):
    pair = {
        "group_id": "fixture-one", "pair_id": "pair-one", "kind": "first_step",
        "source": "fixture", "prefix_match": True,
        "left": {"finish": "act1_complete", "windows": {
            "act1_boss_before_recovery": {
                "status": "alive", "timing": "post_boss_pre_recovery",
                "act1_complete": True, "hp": 21,
            },
        }},
        "right": {"finish": "death", "windows": {
            "act1_boss_before_recovery": {"status": "death"},
        }},
    }
    p = tmp_path / "pairs.json"
    p.write_text(json.dumps([pair]), encoding="utf-8")
    assert main(["explain", "rollout", "--pairs", str(p)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["independent_groups"] == 1
    window = result["strata"][0]["windows"]["act1_boss_before_recovery"]
    assert window["paired_boss_n"] == 1 and window["right_minus_left_pass"] == -1
    assert window["rows"][0]["left"]["finish"] == "act1_complete"
