import pytest

from spire_rsi.explain import blind
from spire_rsi.explain import blind_benchmark as b


def fixture():
    case = {
        "case_id": "secret",
        "scene": "CARD_REWARD",
        "actions": [
            {"action_key": key, "verb": "PICK", "legal": True, "row": i}
            for i, key in enumerate("abc")
        ],
    }
    q, m = blind.make_question(case, "salt")
    t = {
        "case_id": "secret",
        "top_key": "a",
        "allowed_keys": list("abc"),
        "scores": {"a": 1, "b": 0.8, "c": 0},
    }
    return q, dict(teacher=t, mapping=m, case=case, group="block", screen="x", stratum="near_tie")


def test_strict_denominators(tmp_path):
    q, x = fixture()
    inverse = {v: k for k, v in x["mapping"]["by_id"].items()}
    ids = [inverse[k] for k in "bac"]
    pred = dict(ordered_prediction=ids, tie_keys=ids[:2], abstain=False)
    texts = [
        b.compact(pred),
        "拒答",
        b.compact(dict(pred, ordered_prediction=ids[:1])),
        b.compact(dict(ordered_prediction=[], tie_keys=[], abstain=True)),
    ]
    rows = []
    for i, t in enumerate(texts):
        p = b.seal(q, t, tmp_path / str(i))
        rows.append(b.score(p, x, p["prediction_digest"]))
    data = b.summary(rows)["near_tie"]
    assert data["strict_acc1"] == {"n": 4, "value": 0}
    assert data["tie_f1"]["value"] == data["top2"]["value"] == data["tie_hit"]["value"] == 0.25
    assert data["regret"]["mean"] == 0.2 and data["regret"]["n"] == 1
    assert data["pair_total"] == 8 and data["pair_agreement"] == data["abstain_rate"] == 0.25
    with pytest.raises(ValueError, match="prediction_changed"):
        b.score(p, x, "bad-pin")


@pytest.mark.parametrize(
    "bad",
    [
        "pwin",
        "logits",
        "original_row",
        "prob",
        "filename",
        "top_key",
        "ordered_keys",
        "secret-value",
        "run_id",
        "case_id",
    ],
)
def test_leak_guard(bad):
    with pytest.raises(ValueError):
        b.audit({"messages": [{"role": "user", "content": b.compact({bad: 1})}]}, ["secret-value"])


def test_no_teacher_fields_or_order_dependence():
    raw = dict(
        source=dict(id="SAMPLE", kind="card"), verb="PICK", guard_reasons=[], logit=8, prob=1, row=0
    )
    assert b._action(raw) == b._action(dict(raw, logit=0, prob=0, row=7))
    q, x = fixture()
    q2, _ = blind.make_question(x["case"], "new")
    assert not set(x["mapping"]["by_id"]) & {a["id"] for a in q2["actions"]}
    assert all("row" not in a and "action_key" not in a for a in q["actions"])
