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


def _history_items(root: Path, diagnostic: str | None = None):
    """Join approved local partitions and produce the development-only question list."""
    from .history_groups import group_history
    from .history_knowledge import prepare

    def unique(rows):
        result = {row["case_id"]: row for row in rows}
        if len(result) != len(rows):
            raise ValueError("duplicate case_id")
        return result

    index = unique(_read(root / "restricted/index.json"))
    cases = unique(_read(root / "public/cases.json"))
    teachers = unique(_read(root / "restricted/teachers.json"))
    refs = _read(root / "public/reference.json")
    if not cases or not (set(index) == set(cases) == set(teachers) == set(refs)):
        raise ValueError("history partition case identities do not match")
    groups = group_history([{**index[cid], "case": case} for cid, case in cases.items()])
    by_case = {cid: group["group_id"] for group in groups["groups"] for cid in group["members"]}
    if diagnostic is None:
        selected = groups["primary_case_ids"]
    else:
        selected = [cid for cid, row in index.items()
                    if row["alias"] == diagnostic and row["purpose"] == "diagnostic"]
        if len(selected) != 1 or not any(
            group["provenance_complete"] and selected[0] in group["members"]
            for group in groups["groups"]
        ):
            raise ValueError("not a uniquely linked diagnostic")
    items, ledgers = [], []
    for cid in selected:
        case, teacher, ref = cases[cid], teachers[cid], refs[cid]
        zero, added = prepare(case, ref, "EX0"), prepare(case, ref, "EX2-manual")
        eligible = (
            not zero["entries"] and bool(added["entries"])
            and added["comparison_status"] == "ready_public_conditions"
        )
        ledgers.append({
            "alias": index[cid]["alias"], "case_id": cid, "group_id": by_case[cid],
            "eligible": eligible, "EX0": zero, "EX2-manual": added,
            "missing": index[cid]["missing"], "case_source": index[cid]["state_schema"],
        })
        if eligible:
            items.append({
                "case": case, "teacher": teacher, "reference": ref,
                "knowledge": added, "group_id": by_case[cid],
            })
    return items, groups, ledgers, index, teachers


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
    historical = subs.add_parser("history-import", help="read-only local historical log projection")
    historical.add_argument("--runs", type=Path, required=True)
    historical.add_argument("--selections", type=Path, required=True)
    historical.add_argument("--catalog", type=Path)
    historical.add_argument("--output-dir", type=Path, required=True)
    pre = subs.add_parser(
        "real-preflight", help="freeze exact historical EX-S requests; no network"
    )
    pre.add_argument("--history-dir", type=Path, required=True)
    pre.add_argument("--config", type=Path, required=True)
    pre.add_argument("--output-dir", type=Path, required=True)
    pre.add_argument("--diagnostic", help="linked diagnostic alias, never counts as independent")
    pre.add_argument("--max-output-tokens", type=int)
    pre.add_argument("--expected-model", help="exact known response snapshot name")
    pre.add_argument("--retries", type=int, default=1)
    pre.add_argument("--input-price", type=float, help="approved price per million input tokens")
    pre.add_argument("--output-price", type=float, help="approved price per million output tokens")
    pre.add_argument("--currency", help="currency of approved token prices")
    live = subs.add_parser("real-run", help="requires explicit new approval; never default")
    live.add_argument("--plan", type=Path, required=True)
    live.add_argument("--approval", type=Path, required=True)
    live.add_argument("--config", type=Path, required=True)
    live.add_argument("--output-dir", type=Path, required=True)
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
        if args.command == "history-import":
            from .history_import import import_history

            result = import_history(
                args.runs, _read(args.selections), args.output_dir, catalog=args.catalog
            )
            _print(result)
            return 0 if result["status"] == "pass" else 2
        if args.command == "real-preflight":
            from ..config import load_config
            from .history_groups import audit_wire
            from .real_study import build_plan, save_plan

            if not args.config.is_file():
                raise ValueError("missing explicit gateway configuration")
            cfg = load_config(args.config).llm
            items, groups, ledgers, index, teachers = _history_items(
                args.history_dir, args.diagnostic
            )
            if not items or (args.diagnostic is None and not 3 <= len(items) <= 5):
                _print({"status": "blocked", "reason": "insufficient eligible development groups",
                        "eligible_groups": len(items), "real_requests": 0})
                return 2
            plan = build_plan(
                items, model=cfg.model, reasoning_effort=cfg.reasoning_effort,
                max_output_tokens=(cfg.max_tokens if args.max_output_tokens is None
                                   else args.max_output_tokens),
                retries=args.retries, input_per_million=args.input_price,
                output_per_million=args.output_price, currency=args.currency,
                temperature=cfg.temperature, timeout_seconds=cfg.timeout_seconds,
                endpoint=cfg.base_url, expected_model=args.expected_model,
                scope="linked_diagnostic" if args.diagnostic else "primary",
            )
            forbidden = [
                record.get(key) for record in index.values()
                for key in ("source_filename", "run_token", "session_token")
            ] + [teacher.get("source_digest") for teacher in teachers.values()]
            forbidden.extend(
                key for teacher in teachers.values() for key in teacher["allowed_keys"]
            )
            wire_audits = [
                {"request_id": row["request_id"], **audit_wire(
                    row["body"]["messages"], forbidden_values=forbidden
                )}
                for row in plan["requests"]
            ]
            if any(audit["status"] != "pass" for audit in wire_audits):
                _print({"status": "blocked", "reason": "wire_privacy_audit_failed",
                        "audits": wire_audits, "real_requests": 0})
                return 2
            summary = save_plan(plan, args.output_dir)
            _write_new(args.output_dir / "reports" / "grouping.json", groups)
            _write_new(args.output_dir / "reports" / "retrieval-ledger.json", ledgers)
            _write_new(args.output_dir / "metrics" / "coordinator-wire-audit.json", wire_audits)
            pass_gate = all(row["audit"]["status"] == "pass" for row in plan["arm_diffs"])
            _print({**summary, "status": "pass" if pass_gate else "blocked",
                    "selected": len(items), "real_requests": 0,
                    "effect_status": "blocked_unrun"})
            return 0 if pass_gate else 2
        if args.command == "real-run":
            from ..config import load_config
            from .real_study import execute

            if not args.config.is_file():
                raise ValueError("missing explicit gateway configuration")
            result = execute(
                _read(args.plan), _read(args.approval), load_config(args.config).llm,
                args.output_dir,
            )
            _print(result)
            return 0 if result["status"] == "complete" else 2
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    parser.print_help()
    return 0


def round4_trackb(argv=None):
    """Standalone Track B command group. No dispatch without explicit plan pin."""
    import os

    import httpx
    import yaml

    from . import streaming_eval as r4

    parser = argparse.ArgumentParser(prog="run_ex_round4_trackb")
    sub = parser.add_subparsers(dest="stage", required=True)
    sub.add_parser("preflight")
    sub.add_parser("score")
    sub.add_parser("real").add_argument("--approved-digest", required=True)
    args = parser.parse_args(argv)
    repo = Path(__file__).resolve().parents[3]
    artifacts = repo / "artifacts/explain"
    pre = artifacts / "r4-trackb-preflight"
    real = artifacts / "r4-trackb-real"
    if args.stage == "preflight":
        result = r4.preflight(repo.parent / "data", artifacts, pre)
    elif args.stage == "score":
        result = r4.evaluate(pre, real)
    else:
        cfg = yaml.safe_load((repo / "configs/deepseek.local.yaml").read_bytes())["llm"]
        if (cfg["model"], cfg["base_url"], cfg["api_key_env"]) != (
                r4.MODEL, r4.BASE, "SPIRE_LLM_API_KEY"):
            raise ValueError("unplanned_provider")
        key = os.environ.get(cfg["api_key_env"])
        if not key:
            raise ValueError("missing_official_credential")
        plan = r4.bench.read(pre / "public/plan.json")
        with httpx.Client(proxy=r4.PROXY, trust_env=False, timeout=120, follow_redirects=False,
                          headers={"Authorization": "Bearer " + key,
                                   "Content-Type": "application/json"}) as client:
            result = r4.execute(plan, args.approved_digest, real, client)
    _print(result)
    return 0


def round45(argv=None):
    """Round 4.5 CLI: calibrated B1 blind + anchored B3 sidebar 2x2 + R4 regression."""
    import os

    import httpx
    import yaml

    from . import blind_benchmark as bench
    from . import round45_eval as r45
    from . import streaming_eval as r4

    parser = argparse.ArgumentParser(prog="run_ex_round45")
    sub = parser.add_subparsers(dest="stage", required=True)
    sub.add_parser("preflight")
    sub.add_parser("score")
    real_p = sub.add_parser("real")
    real_p.add_argument("--approved-digest", required=True)
    real_p.add_argument("--use-wincred", action="store_true")
    args = parser.parse_args(argv)
    repo = Path(__file__).resolve().parents[3]
    artifacts = repo / "artifacts/explain"
    pre = artifacts / "r45-preflight"
    real = artifacts / "r45-real"
    if args.stage == "preflight":
        result = r45.preflight_r45(repo.parent / "data", artifacts, pre)
    elif args.stage == "score":
        result = r45.evaluate_r45(pre, real)
    else:
        cfg = yaml.safe_load((repo / "configs/deepseek.local.yaml").read_bytes())["llm"]
        if (cfg["model"], cfg["base_url"], cfg["api_key_env"]) != (
            r4.MODEL,
            r4.BASE,
            "SPIRE_LLM_API_KEY",
        ):
            raise ValueError("unplanned_provider")
        key = os.environ.get(cfg["api_key_env"])
        if not key and args.use_wincred:
            sys.path.insert(0, str(repo.parent))
            from src.integration.wincred import WindowsCredential, wipe  # type: ignore

            raw = WindowsCredential().read()
            if raw:
                key = raw.decode("ascii")
                wipe(raw)
        if not key:
            raise ValueError("missing_official_credential")
        plan = bench.read(pre / "public/plan.json")
        with httpx.Client(
            proxy=r4.PROXY,
            trust_env=False,
            timeout=180,
            follow_redirects=False,
            headers={
                "Authorization": "Bearer " + key,
                "Content-Type": "application/json",
            },
        ) as client:
            result = r45.execute_r45(plan, args.approved_digest, real, client)
    _print(result)
    return 0
