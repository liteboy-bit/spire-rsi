"""Research-only entry points. No model calls or Host startup by default."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _read(path: Path) -> Any:
    from .records import loads

    return loads(path.read_text(encoding="utf-8"))


def _print(result: Any) -> None:
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


def _t4():
    from .public import minimal_t4
    from .records import digest

    case, rows = minimal_t4()
    a, b, skip = (rows[i] for i in range(3))
    teacher = {
        "schema": "ex.teacher/1",
        "case_id": case["case_id"],
        "layer": "advisor",
        "ordered_keys": [skip, a, b],
        "allowed_keys": [skip, a, b],
        "banned": {},
        "forced_key": None,
        "top_key": skip,
        "scores": {a: -1.2, b: -2.7, skip: 0.0},
        "history_status": "fixture",
        "source_digest": digest({"source": "manual_T4", "scores": [-1.2, -2.7, 0]}),
    }
    return case, teacher


def _write_new(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)


def _probe_report(case, record, calibration):
    from .evidence import intervention
    from .metrics import direction_record

    if case["case_id"] != record["case_id"]:
        raise ValueError("intervention case mismatch")
    before, after = record.get("before"), record.get("after")
    pair = record.get("reference_pair")
    if not before or not after or not pair:
        return {"status": "blocked", "reason": "missing_valid_pair", "source": record.get("source")}
    legal = {a["action_key"] for a in case["actions"] if a.get("legal") is True}
    if set(before["allowed_keys"]) != legal or set(after["allowed_keys"]) != legal:
        raise ValueError("intervention legal set mismatch")
    fp = before.get("model_fingerprint")
    checks = record.get("verification", {})
    source = record.get("source")
    source_ok = calibration and source is not None and calibration.get("source") == source
    group = case.get("group_id")
    independent = (
        calibration and calibration.get("independent") is True and group
        and calibration.get("groups") and group not in calibration["groups"] and fp
        and calibration.get("fingerprint") == fp and source_ok
    )
    obs = {
        "comparison": pair, "pair_id": record.get("pair_id"), "status": record.get("status"),
        "pre_registered": bool(record.get("pre_registered")),
        "single_factor_verified": checks.get("mutation", {}).get("valid") is True,
        "same_version_layer_scale": (
            fp == after.get("model_fingerprint") and before.get("layer") == after.get("layer")
            and before.get("score_scale") == after.get("score_scale") == "logit"
            and before.get("forced_key") is None and after.get("forced_key") is None
            and before.get("argmax_ok") is True and after.get("argmax_ok") is True
        ),
        "baseline_reproduced": (
            checks.get("structure_exact") is True and checks.get("repeat_max_abs_error") == 0
            and checks.get("inverse_max_abs_error") == 0
        ),
        "before_allowed": before["allowed_keys"], "after_allowed": after["allowed_keys"],
        "before_scores": before["scores"], "after_scores": after["scores"],
        "calibrated_tolerance": calibration["error_band"] if independent else None,
        "calibration_fingerprint": fp if independent else None,
    }
    evidence = intervention(case, obs)
    metric = None
    if evidence["status"] == "valid":
        metric = direction_record(before["scores"], after["scores"], pair, calibration, fp)
        if metric["delta_gap"] != evidence["delta"]:
            raise ValueError("direction/evidence delta mismatch")
    return {
        "status": "pass" if metric is not None else "blocked",
        "source": source, "real_effect_status": "blocked" if source == "fixture" else "not_run",
        "research_only": True, "evidence": evidence, "metric": metric,
    }


def _parser():
    parser = argparse.ArgumentParser(prog="spire-rsi explain")
    subs = parser.add_subparsers(dest="command")
    audit = subs.add_parser("audit", help="read-only full-candidate audit; default manual T4")
    audit.add_argument("--case", type=Path)
    audit.add_argument("--teacher", type=Path)
    audit.add_argument("--json", action="store_true")
    smoke = subs.add_parser("smoke", help="EX-S offline request/reply fixture workflow")
    smoke.add_argument("--output-dir", type=Path, required=True)
    answer = subs.add_parser("answer", help="compose a request only; no provider invocation")
    answer.add_argument("--case", type=Path, required=True)
    answer.add_argument("--context", type=Path, required=True)
    answer.add_argument(
        "--mode", choices=["quick", "compare", "alternative", "streamer", "blind"], required=True
    )
    rollout = subs.add_parser("rollout", help="summarize existing paired windows; no Host startup")
    rollout.add_argument("--pairs", type=Path, required=True)
    preflight = subs.add_parser("preflight", help="inspect an explicit trusted local profile")
    preflight.add_argument("--manifest", type=Path, required=True)
    preflight.add_argument("--capability", choices=["I", "H"], required=True)
    capture = subs.add_parser("capture", help="validate a local import bundle; no collection")
    capture.add_argument("--bundle", type=Path, required=True)
    frame = subs.add_parser("frame-check", help="validate named frame tables; no inference")
    frame.add_argument("--frame", type=Path, required=True)
    frame.add_argument("--profile", type=Path, required=True)
    blind = subs.add_parser("predict", help="create a blind question and isolated scorer map")
    blind.add_argument("--case", type=Path, required=True)
    blind.add_argument("--nonce", required=True)
    blind.add_argument("--output-dir", type=Path, required=True)
    seal = subs.add_parser("seal", help="seal a short-ID prediction, before revealing teacher")
    seal.add_argument("--question", type=Path, required=True)
    seal.add_argument("--prediction", type=Path, required=True)
    seal.add_argument("--output", type=Path, required=True)
    score = subs.add_parser("score", help="verify pinned prediction before scoring")
    score.add_argument("--locked", type=Path, required=True)
    score.add_argument("--receipt", required=True)
    score.add_argument("--mapping", type=Path, required=True)
    score.add_argument("--teacher", type=Path, required=True)
    evidence = subs.add_parser("evidence", help="research-only candidate pair evidence")
    evidence.add_argument("--case", type=Path, required=True)
    evidence.add_argument("--teacher", type=Path, required=True)
    probe = subs.add_parser("probe-report", help="score a previously verified intervention")
    probe.add_argument("--case", type=Path, required=True)
    probe.add_argument("--record", type=Path, required=True)
    probe.add_argument("--calibration", type=Path)
    for name in ("study", "followups"):
        sub = subs.add_parser(name, help="offline fixture workflow; no real model use")
        sub.add_argument("--output-dir", type=Path, required=True)
    evaluate = subs.add_parser("evaluate", help="L1 screen of existing answer records")
    evaluate.add_argument("--pair", type=Path, required=True)
    evaluate.add_argument("--rubric", type=Path, required=True)
    propose = subs.add_parser("propose", help="generate atomic data-only candidate descriptions")
    propose.add_argument("--failures", type=Path, required=True)
    propose.add_argument("--parent", type=Path, required=True)
    propose.add_argument("--limits", type=Path, required=True)
    export = subs.add_parser("export", help="verify package admission only; no deployment")
    export.add_argument("--package", type=Path, required=True)
    export.add_argument("--consumer", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "audit":
            from .audit import compare
            from .records import validate

            if bool(args.case) != bool(args.teacher):
                parser.error("--case and --teacher must be supplied together")
            case, teacher = (
                (_read(args.case), _read(args.teacher)) if args.case else _t4()
            )
            result = compare(validate("case", case), validate("teacher", teacher))
            if args.json:
                _print(result)
            else:
                print("人工 T4 夹具，非实测教师结果。" if not args.case else "输入记录审计。")
                print(result["text"])
            return 0 if result["status"] == "pass" else 1
        if args.command == "smoke":
            from .smoke import demo_cases, run

            output = args.output_dir
            if output.exists() and (not output.is_dir() or any(output.iterdir())):
                parser.error("--output-dir must be new or empty; never overwrite a run")
            result = run(demo_cases(), output)
            _print(result)
            gate_fail = any(
                check["deterministic_gate"] == "fail" for check in result["l1"]
            )
            return 0 if result["flow_status"] == "pass" and not gate_fail else 1
        if args.command == "answer":
            from .questions import compose

            _print(compose(_read(args.case), args.mode, _read(args.context)))
            return 0
        if args.command == "rollout":
            from .branches import summarize

            _print(summarize(_read(args.pairs)))
            return 0
        if args.command == "preflight":
            from .sources import inspect

            result = inspect(_read(args.manifest), args.capability)
            _print(result)
            return 0 if result["status"] == "pass" else 2
        if args.command == "capture":
            from .capture import read_bundle

            result = read_bundle(args.bundle)
            _print({
                "status": result["status"], "source": result["source"],
                "transport": result["transport"], "capabilities": result["capabilities"],
                "public_count": len(result["public"]), "teacher_count": len(result["restricted"]),
                "replayable_count": len(result["frame_handles"]),
            })
            return 0 if result["status"] == "pass" else 2
        if args.command == "frame-check":
            from .invariants import check

            result = check(_read(args.frame), _read(args.profile))
            _print(result)
            return 0 if result["status"] == "pass" else 1
        if args.command == "predict":
            from .blind import make_question

            output = args.output_dir
            if output.exists() and (not output.is_dir() or any(output.iterdir())):
                parser.error("--output-dir must be new or empty; never overwrite a run")
            question, mapping = make_question(_read(args.case), args.nonce)
            _write_new(output / "public" / "question.json", question)
            _write_new(output / "restricted" / "mapping.json", mapping)
            _print({"status": "pass", "question_id": question["question_id"]})
            return 0
        if args.command == "seal":
            from .blind import seal_prediction

            result = seal_prediction(_read(args.question), _read(args.prediction), args.output)
            _print({"status": "pass" if result["valid"] else "invalid",
                    "prediction_digest": result["prediction_digest"]})
            return 0 if result["valid"] else 1
        if args.command == "score":
            from .blind import reveal

            result = reveal(
                args.locked, args.receipt, _read(args.mapping), lambda _case: _read(args.teacher)
            )
            _print(result)
            return 0
        if args.command == "evidence":
            from .audit import compare
            from .evidence import build

            case, teacher = _read(args.case), _read(args.teacher)
            _print(build(case, compare(case, teacher)))
            return 0
        if args.command == "probe-report":
            result = _probe_report(
                _read(args.case), _read(args.record),
                _read(args.calibration) if args.calibration else None,
            )
            _print(result)
            return 0 if result["status"] == "pass" else 2
        if args.command in {"study", "followups"}:
            from .smoke import Budget, demo_study_cases, run, run_followups

            output = args.output_dir
            if output.exists() and (not output.is_dir() or any(output.iterdir())):
                parser.error("--output-dir must be new or empty; never overwrite a run")
            result = run_followups(output) if args.command == "followups" else run(
                demo_study_cases(), output, study="EX-09", arms=("EX0", "EX1", "EX2"),
                budget=Budget(max_requests=80),
            )
            _print(result)
            return 0 if result["flow_status"] == "pass" and all(
                check["deterministic_gate"] == "pass" for check in result["l1"]
            ) else 1
        if args.command == "evaluate":
            from .evaluate import screen

            result = screen(_read(args.pair), _read(args.rubric))
            _print(result)
            return 1 if result["deterministic_gate"] == "fail" else 0
        if args.command == "propose":
            from .improve import propose

            _print(propose(_read(args.failures), _read(args.parent), _read(args.limits)))
            return 0
        if args.command == "export":
            from .export import verify

            result = verify(_read(args.package), _read(args.consumer) if args.consumer else None)
            _print(result)
            return 0 if result["status"] == "pass" else 2
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    parser.print_help()
    return 0
