"""Only hand-built fixtures; no local installation, credentials or saved run is required."""

import copy
import hashlib
import json
from pathlib import Path

import pytest

from spire_rsi.explain import capture, profiles, sources, teacher


def data(obj):
    return json.dumps(obj, ensure_ascii=False).encode()


def action(verb, source, instance):
    identity = dict(
        verb=verb,
        source=source,
        target=None,
        instance=instance,
        target_instance=None,
        upgrade=None,
        slot=None,
        position=None,
    )
    return dict(identity, action_key="ak_" + profiles.digest(identity)[:32], legal=True)


ACTS = [
    action("PICK_OFFER_CARD", "card:A", "fixture-a"),
    action("PICK_OFFER_CARD", "card:B", "fixture-b"),
    action("SKIP", None, None),
]
A, B, S = [v["action_key"] for v in ACTS]


def sample(source="live_capture_v0115"):
    g, a = profiles.SOURCES[source]
    snap = {
        "schema": "ex.case/1",
        "case_id": "sample",
        "scene": "CARD_REWARD",
        "role": "IRONCLAD",
        "ascension": 10,
        "act": 1,
        "floor": None,
        "game_build": g,
        "actions": copy.deepcopy(ACTS),
        **{
            group: {"status": "unknown", "source": "public_snapshot", "reason": "not_recorded"}
            for group in ("player", "deck", "map", "inventory", "links", "selection")
        },
        "facts": [],
        "missing": [{"field": "map", "reason": "not_observed"}],
    }
    event = {
        "session": "q-2",
        "event_id": "n-1",
        "tick": 11,
        "public_digest": profiles.digest(snap),
    }
    meta = {
        "schema": "ex.teacher/1",
        "case_id": "sample",
        "source": source,
        "source_digest": event["public_digest"],
        "layer": "advisor",
        "history_status": "partial",
        "ordered_keys": [S, A, B],
        "allowed_keys": [A, B, S],
        "top_key": S,
        "forced_key": None,
        "banned": {},
        "scores": {S: 0.0, A: -1.2, B: -2.7},
        "score_type": "logit",
        "observed": {"request": event, "reply": dict(event, tick=12)},
        "peek": False,
        "stale": False,
    }
    g, a = profiles.SOURCES[source]
    manifest = {
        "schema": "ex.manifest/1",
        "experiment_id": "preflight-01",
        "source": source,
        "transport": "import",
        "game_build": g,
        "advisor_version": a,
        "role": "IRONCLAD",
        "ascension": 10,
        "mode": "standard",
        "codec": "Calc6r4",
        "reset_flags": profiles.FLAGS,
        "table_count": 3,
        "resource_digests": {"checkpoint": "f" * 64},
    }
    return snap, meta, manifest


def bundle(path, snap, meta, m, frame=None):
    files = {"public/sample.json": data(snap)}
    if meta is not None:
        files["restricted/sample.json"] = data(meta)
    if frame is not None:
        files["restricted/sample.frame"] = frame
    m = dict(
        m,
        members={
            n: {"bytes": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in files.items()
        },
    )
    for k, d in files.items():
        f = path / k
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(d)
    (path / "manifest.json").write_bytes(data(m))
    return m


@pytest.mark.parametrize("source", list(profiles.SOURCES))
def test_two_sources_are_not_combined(tmp_path, source):
    snap, reply, m = sample(source)
    bundle(tmp_path, snap, reply, m)
    result = capture.read_bundle(tmp_path)
    assert result["source"] == source
    assert result["transport"] == "import"
    assert result["capabilities"]["sample"] == "question_only"
    assert result["public"]["sample"] == snap
    assert "scores" not in str(snap)
    assert result["restricted"]["sample"]["margin"] == pytest.approx(1.2)
    assert result["frame_handles"] == {}


def test_question_only_needs_no_i_h(tmp_path):
    snap, _, m = sample()
    bundle(tmp_path, snap, None, m)
    result = capture.read_bundle(tmp_path)
    assert result["public"] == {"sample": snap}
    assert result["restricted"] == result["frame_handles"] == {}


@pytest.mark.parametrize(
    "edit,err",
    [
        (lambda p, t, m: m.update(game_build="v0.114.0"), "source_version"),
        (lambda p, t, m: p.update(seed=0), "undeclared_public"),
        (lambda p, t, m: p["actions"][0].update(label="someone's note"), "undeclared_public"),
        (lambda p, t, m: p.update(deck={"HDRAW": []}), "undeclared_public"),
        (lambda p, t, m: p.update(reason="arbitrary private text"), "private_or_free_text"),
        (lambda p, t, m: m.update(schema="ex.manifest/2"), "unknown_manifest"),
        (lambda p, t, m: t.update(stale=True), "stale_or_peek"),
        (lambda p, t, m: t.update(peek=True), "stale_or_peek"),
        (lambda p, t, m: t["observed"]["reply"].update(tick=1), "stale_or_peek"),
        (lambda p, t, m: t["observed"]["reply"].update(session="other"), "wrong_session"),
        (lambda p, t, m: t.update(layer="client"), "missing_client_screen"),
        (lambda p, t, m: t.update(source_digest="1" * 64), "unpaired_teacher"),
        (lambda p, t, m: t["ordered_keys"].pop(), "action_set_mismatch"),
        (lambda p, t, m: t.update(scores={S: float("inf")}), "nonfinite"),
        (lambda p, t, m: t.update(score_type="display_only"), "do_not_reconstruct"),
    ],
)
def test_rejects(tmp_path, edit, err):
    p, t, m = sample()
    edit(p, t, m)
    bundle(tmp_path, p, t, m)
    with pytest.raises(profiles.Invalid, match=err):
        capture.read_bundle(tmp_path)


def test_separate_client_observation(tmp_path):
    p, t, m = sample()
    t["observed"]["display"] = dict(t["observed"]["reply"], tick=13)
    t.update(layer="client", score_type="display_only", scores=None)
    bundle(tmp_path, p, t, m)
    obs = capture.read_bundle(tmp_path)["restricted"]["sample"]
    assert obs["layer"] == "client" and obs["margin"] is None
    assert all(v is None for v in obs["scores"].values())


def test_inventory_and_digest(tmp_path):
    p, t, m = sample()
    bundle(tmp_path, p, t, m)
    path = tmp_path / "public/sample.json"
    path.write_bytes(path.read_bytes().replace(b"card:A", b"card:C"))
    with pytest.raises(profiles.Invalid, match="member_digest"):
        capture.read_bundle(tmp_path)
    (tmp_path / "unexpected.txt").touch()
    with pytest.raises(profiles.Invalid, match="unknown_bundle_directory"):
        capture.read_bundle(tmp_path)


def test_duplicate_and_scope():
    for b in (b'{"x":0,"x":1}', b'{"x":1e999}', b'{"x":NaN}', b"[]\xff"):
        with pytest.raises(profiles.Invalid):
            profiles.strict_json(b)
    with pytest.raises(profiles.Invalid, match="missing_bundle"):
        capture.read_bundle(Path("no-such-ex-bundle-qa"))
    with pytest.raises(profiles.Invalid, match="portable_manifest"):
        sources.inspect({"members": {}}, "I")


def test_frame_requires_verified_adapter_and_parity(tmp_path):
    p, t, m = sample()
    blob = b"hand-built permitted table fixture; not an OBS"
    bundle(tmp_path, p, t, m, frame=blob)
    with pytest.raises(profiles.Invalid, match="unverified_frame_codec"):
        capture.read_bundle(tmp_path)

    def check(b, manifest, case, reference):
        return {
            "status": "pass",
            "case_id": case["case_id"],
            "table_count": 3,
            "frame_sha256": hashlib.sha256(b).hexdigest(),
            "public_digest": profiles.digest(case),
            "all_columns_whitelisted": True,
            "model_fingerprint": "f" * 64,
            "handle": "fixture-only",
            "recomputed": reference,
        }

    result = capture.read_bundle(tmp_path, verify_frame=check)
    assert result["frame_handles"]["sample"] == "fixture-only"

    def drift(*args):
        out = copy.deepcopy(check(*args))
        out["recomputed"]["scores"][B] = -2.8
        return out

    with pytest.raises(profiles.Invalid, match="clean_output_drift"):
        capture.read_bundle(tmp_path, verify_frame=drift)


def test_guard_strata():
    p, t, _ = sample()
    f = {
        "case_id": "sample",
        "source_digest": profiles.digest(p),
        "action_keys": [a["action_key"] for a in p["actions"]],
    }

    def normalize():
        return teacher.normalize(f, t, layer="advisor", history_status="partial")

    t.update(forced_key=S)
    assert normalize()["margin_reason"] == "guard_forced"
    t.update(forced_key=None, allowed_keys=[S], banned={A: "guard", B: "guard"})
    assert normalize()["margin_reason"] == "single_legal_action"
    t.update(allowed_keys=list(t["ordered_keys"]), banned={})
    t["scores"][A] = 0.5
    assert normalize()["margin_reason"] == "top_argmax_mismatch"
    t["scores"].pop(A)
    assert normalize()["margin_reason"] == "missing_comparable_logits"


def test_missing_history_does_not_relabel_guard_output():
    p, t, _ = sample()
    f = {
        "case_id": "sample",
        "source_digest": profiles.digest(p),
        "source": "host_v0114",
        "action_keys": [a["action_key"] for a in p["actions"]],
        "clean_status": "pass",
        "model_fingerprint": "f" * 64,
    }

    class Backend:
        def infer(self, frame, history, layer):
            return dict(t, layer=layer)

    profile = {
        "status": "pass",
        "backend": Backend(),
        "source": "host_v0114",
        "model_fingerprint": "f" * 64,
    }
    assert teacher.infer(f, None, profile)["layer"] == "policy"
    h = {"case_id": "sample", "source_digest": profiles.digest(p), "status": "verified"}
    assert teacher.infer(f, h, profile)["layer"] == "advisor"
    assert teacher.infer(None, h, profile)["status"] == "blocked"
    with pytest.raises(profiles.Invalid, match="wrong_history"):
        teacher.infer(f, dict(h, case_id="other"), profile)
    with pytest.raises(profiles.Invalid, match="frame_profile"):
        teacher.infer(dict(f, source="live_capture_v0115"), h, profile)


def test_i_h_are_independent(tmp_path):
    _, _, m = sample()
    m.update(device="cpu", precision="float32")
    m["files"] = {}
    for name in (*profiles.I_FILES, "removal"):
        p = tmp_path / (profiles.WEIGHT if name == "checkpoint" else name)
        obj = (
            {"version": m["game_build"]}
            if name == "release"
            else {"version": m["advisor_version"]}
            if name == "advisor_manifest"
            else {"part": name}
        )
        p.write_bytes(data(obj))
        m["files"][name] = {"path": str(p), "sha256": profiles.sha_file(p)}
    m["runtime"] = {
        "role": "IRONCLAD",
        "version": 97070,
        "dread": False,
        "weights": "ema",
        "reset_flags": profiles.FLAGS,
        "dtype": "torch.float32",
        "device": "cpu",
        "checkpoint_sha256": m["files"]["checkpoint"]["sha256"],
        "tables": (
            "SEATS CARDS VARS CREATURES POWERS INTENTS RELICS POTIONS ORBS "
            "ARROWS MAP_NODES MAP_EDGES OPTIONS REFS CELLS ACTIONS"
        ).split(),
    }
    assert sources.inspect(m, "I")["status"] == "pass"  # trusted fixture pin + fake CPU probe
    assert sources.inspect(m, "H")["status"] == "blocked"
    m["files"]["checkpoint"]["path"] = str(tmp_path)
    assert sources.inspect(m, "I")["checks"]["checkpoint"]["reason"] == "ambiguous_weight_directory"
    assert sources.inspect({}, "I")["status"] == sources.inspect({}, "H")["status"] == "blocked"
    m.update(role="SILENT", advisor_version="1.7.4")
    assert {"version", "role"} <= set(sources.inspect(m, "I")["missing"])


@pytest.mark.parametrize(
    "bad",
    [
        {"budget": {"note": "unexpected"}},
        {"resource_digests": {"unknown": "0" * 64}},
        {"split_id": "not a source field"},
        {"precision": "unrecognized"},
    ],
)
def test_rejects_unrecognized_manifest_metadata(tmp_path, bad):
    p, t, m = sample()
    bundle(tmp_path, p, t, dict(m, **bad))
    with pytest.raises(profiles.Invalid):
        capture.read_bundle(tmp_path)


def test_older_visible_transcriptions_never_become_true_frames(tmp_path):
    data_ = {
        "evidence_type": "owner_screenshot_visible_hud_transcription",
        "schema_version": 1,
        "kind": "CARD_REWARD",
        "character": "IRONCLAD",
        "act": 1,
        "floor": 2,
        "legal_action_count_displayed": 2,
        "recommendations": [
            {"rank": 1, "label": "Example skip", "delta_logit_displayed": 0},
            {"rank": 2, "label": "Example choose", "delta_logit_displayed": -2.1},
        ],
    }
    p = tmp_path / "hud.json"
    p.write_bytes(data(data_))
    labels = {"Example skip": "z", "Example choose": "a"}
    report = capture.read_reviewed_hud(p, "legacy-case", labels)
    assert report["frame_handle"] is None and report["capability"] == "question_only"
    assert report["public"]["display_refs"] == ["a", "z"]
    assert report["restricted"]["display_order"] == ["z", "a"]
    assert report["restricted"]["scores"] is None
    with pytest.raises(profiles.Invalid, match="incomplete_display"):
        capture.read_reviewed_hud(p, "legacy-case", {})
    p.write_bytes(data(dict(data_, kind="MAP_PREVIEW")))
    with pytest.raises(profiles.Invalid, match="unconfirmed_or_stale"):
        capture.read_reviewed_hud(p, "legacy-case", labels)


def test_w1_transfer_and_target_binding(tmp_path):
    from spire_rsi.explain.public import project

    snap, _, m = sample()
    raw = {k: snap[k] for k in ("scene", "role", "game_build", "ascension", "case_id")}
    raw["actions"] = [dict(a, row=i + 5) for i, a in enumerate(ACTS)]
    rendered, local_rows = project(raw)
    clean = capture.portable_case(rendered)
    assert clean["actions"][0]["action_key"] == local_rows[5]
    assert "label" not in clean["actions"][0]
    bundle(tmp_path, clean, None, m)
    assert capture.read_bundle(tmp_path)["public"]["sample"] == clean
    clean["actions"][0]["target"] = "enemy:OTHER"
    bundle(tmp_path, clean, None, m)
    with pytest.raises(profiles.Invalid, match="action_identity"):
        capture.read_bundle(tmp_path)


@pytest.mark.parametrize(
    "declared", [None, "unavailable", "display_only", "probability", "unknown"]
)
def test_normalize_never_exposes_nonlogit_values(declared):
    public, raw, _ = sample()
    raw.update(score_type=declared, scores={S: 0.8, A: 0.15, B: 0.05})
    frame = {
        "case_id": public["case_id"],
        "source_digest": profiles.digest(public),
        "action_keys": [a["action_key"] for a in public["actions"]],
    }
    out = teacher.normalize(frame, raw, history_status="partial", layer="advisor")
    assert out["scores"] == {S: None, A: None, B: None}
    assert out["top_key"] == S and out["ordered_keys"] == [S, A, B]
    assert out["margin"] is None and out["margin_reason"] == "missing_comparable_logits"
    assert out["score_type"] == ("display_only" if declared == "display_only" else "unavailable")
    assert raw["scores"][S] == 0.8  # receiver never rewrites source data


@pytest.mark.parametrize(
    "extras, trusted",
    [
        ({}, True),
        ({"same_scale": True, "score_origin": "native_reply"}, True),
        ({"same_scale": False}, False),
        ({"same_scale": None}, False),
        ({"score_kind": "probability"}, False),
        ({"rounded": True}, False),
        ({"score_origin": "unverified"}, False),
        ({"score_scale": ["a", "b"]}, False),
    ],
)
def test_imported_same_reply_scale_reaches_audit_and_scorer(tmp_path, extras, trusted):
    from spire_rsi.explain.audit import compare
    from spire_rsi.explain.blind import make_question, seal_prediction
    from spire_rsi.explain.metrics import score

    snap, raw, m = sample()
    raw.update(extras)
    bundle(tmp_path, snap, raw, m)
    initial = (tmp_path / "restricted/sample.json").read_bytes()
    pairs = capture.read_bundle(tmp_path)
    result = pairs["restricted"]["sample"]
    assert (tmp_path / "restricted/sample.json").read_bytes() == initial
    assert result["same_scale"] is trusted and result["ordered_keys"] == [S, A, B]
    audit = compare(snap, result)
    assert audit["margin"] == (pytest.approx(1.2) if trusted else None)
    # W2 short-ID outputs do not depend on or see logits.
    q, private = make_question(snap, "w3-receiver-test")
    first_a = next(k for k, v in private["by_id"].items() if v == A)
    pred = seal_prediction(q, {"ordered_prediction": [first_a], "tie_keys": [], "abstain": False})
    scored = score(pred, result, private)
    assert scored["regret"] == (pytest.approx(1.2) if trusted else None)
    if not trusted:
        assert all(v is None for v in result["scores"].values())


def test_guard_rewrite_and_display_cannot_launder_logits():
    snap, t, _ = sample()
    f = dict(case_id="sample", source_digest=profiles.digest(snap), action_keys=[S, A, B])
    original = teacher.normalize(
        f, dict(t, guard_rewritten=True), history_status="verified", layer="advisor"
    )
    assert original["guard_rewritten"] is True and original["margin_reason"] == "guard_rewritten"
    display = teacher.normalize(
        f, dict(t, layer="client"), history_status="partial", layer="client"
    )
    assert display["same_scale"] is False and display["scores"] == {S: None, A: None, B: None}
