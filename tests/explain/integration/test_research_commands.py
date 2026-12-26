"""Coordinator commands exercise only local, explicitly separated records."""
import json

from spire_rsi.cli import main
from spire_rsi.explain.commands import _probe_report, _t4


def _write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return str(path)


def test_blind_cli_seal_then_reveal(tmp_path, capsys):
    case, teacher = _t4()
    output = tmp_path / "blind"
    case_path = _write(tmp_path / "case.json", case)
    teacher_path = _write(tmp_path / "teacher.json", teacher)
    assert main(["explain", "predict", "--case", case_path, "--nonce", "test-nonce",
                 "--output-dir", str(output)]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "pass"
    qpath = output / "public/question.json"
    mpath = output / "restricted/mapping.json"
    mapping = json.loads(mpath.read_text(encoding="utf8"))
    q = qpath.read_text(encoding="utf8")
    assert "top_key" not in q and "scores" not in q and "by_id" not in q
    assert all(k not in q for k in teacher["allowed_keys"])
    a = next(sid for sid, key in mapping["by_id"].items() if teacher["scores"][key] == -1.2)
    pred = _write(tmp_path / "prediction.json", {"ordered_prediction": [a], "tie_keys": [a]})
    locked = str(tmp_path / "locked.json")
    assert main(["explain", "seal", "--question", str(qpath), "--prediction", pred,
                 "--output", locked]) == 0
    receipt = json.loads(capsys.readouterr().out)["prediction_digest"]
    args = ["explain", "score", "--locked", locked, "--receipt", receipt,
            "--mapping", str(mpath), "--teacher", teacher_path]
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["regret"] == 1.2 and result["strict_hit"] == 0
    args[args.index(receipt)] = "bad"
    assert main(args) == 2
    assert main(["explain", "evidence", "--case", case_path, "--teacher", teacher_path]) == 0
    assert json.loads(capsys.readouterr().out)


def test_preflight_and_frame_check_block_missing_environment(tmp_path, capsys):
    empty = _write(tmp_path / "empty.json", {})
    assert main(["explain", "preflight", "--manifest", empty, "--capability", "H"]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "blocked"
    assert main(["explain", "frame-check", "--frame", empty, "--profile", empty]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "fail"


def test_probe_bridge_calibration_gates_and_preserves_fixture():
    case = {"case_id": "toy", "group_id": "eval-fixture", "scene": "CARD_REWARD",
            "actions": [{"action_key": k, "legal": True} for k in ["A", "B", "skip"]]}
    z = {"allowed_keys": ["A", "B", "skip"], "layer": "policy", "score_scale": "logit",
         "model_fingerprint": "toy-model", "forced_key": None, "argmax_ok": True}
    record = {"case_id": "toy", "pair_id": "p", "source": "fixture", "status": "pass",
              "reference_pair": ["A", "skip"], "pre_registered": {"op": "replace"},
              "before": {**z, "scores": {"A": -1.2, "B": -2.7, "skip": 0.0}},
              "after": {**z, "scores": {"A": -0.2, "B": -2.7, "skip": 0.0}},
              "verification": {"mutation": {"valid": True}, "structure_exact": True,
                               "repeat_max_abs_error": 0, "inverse_max_abs_error": 0}}
    assert _probe_report(case, record, None)["status"] == "blocked"
    cal = {"fingerprint": "toy-model", "source": "fixture", "independent": True,
           "groups": ["cal-fixture"], "error_band": 0}
    result = _probe_report(case, record, cal)
    assert result["status"] == "pass" and result["real_effect_status"] == "blocked"
    assert result["metric"]["delta_gap"] == 1.0
    assert _probe_report(case, record, {**cal, "groups": ["eval-fixture"]})["status"] == "blocked"
    assert _probe_report(case, record, {**cal, "source": "real"})["status"] == "blocked"
