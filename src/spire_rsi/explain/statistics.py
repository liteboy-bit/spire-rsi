"""Pre-registered, group-paired analysis. Simulated screenings never authorize release."""
from datetime import UTC, datetime
from math import isfinite
from random import Random
from statistics import mean

from .splits import digest

_REQUIRED = {
    "primary_metric", "sample_size_basis", "min_groups", "noninferiority_margin",
    "exclusion_rules", "multiplicity", "seed", "repetitions", "model_version",
    "game_build", "role", "test_split_digest",
}


def freeze(candidate, registration):
    """Produce a pin before any independent test access, one immutable candidate."""
    if not isinstance(candidate, dict) or not candidate.get("artifact_id") or not candidate.get(
        "parent"
    ):
        raise ValueError("need_one_candidate_with_parent")
    change = candidate.get("single_change")
    if not (isinstance(change, str) and change.strip() or isinstance(change, dict) and len(change)):
        raise ValueError("missing_single_change")
    if any(k not in registration or registration[k] in ("", None) for k in _REQUIRED):
        raise ValueError("incomplete_preregistration")
    if (type(registration["min_groups"]) is not int or registration["min_groups"] < 2
            or type(registration["repetitions"]) is not int or registration["repetitions"] < 100
            or type(registration["seed"]) is not int
            or type(registration["noninferiority_margin"]) not in (int, float)
            or not isfinite(registration["noninferiority_margin"])
            or registration["noninferiority_margin"] > 0):
        raise ValueError("invalid_design")
    if not isinstance(registration["exclusion_rules"], list) or not registration["multiplicity"]:
        raise ValueError("missing_exclusion_or_multiplicity_rule")
    frozen = {
        "schema": "ex.preregistration/1", "candidate_digest": digest(candidate),
        "candidate_id": candidate["artifact_id"], "parent_id": candidate["parent"],
        "registration": dict(registration), "locked_at": datetime.now(UTC).isoformat(),
    }
    frozen["registration_digest"] = digest(frozen)
    return frozen


def _percentile(ordered, q):
    point = (len(ordered) - 1) * q
    left = int(point)
    if left + 1 == len(ordered):
        return ordered[left]
    return ordered[left] + (point - left) * (ordered[left + 1] - ordered[left])


def paired(rows, *, seed=0, repetitions=2000):
    """Within-group matched prompts first; bootstrap the independent groups, not turns."""
    if type(repetitions) is not int or repetitions < 100:
        raise ValueError("insufficient_bootstrap_repetitions")
    rows = list(rows)
    groups, seen, failures, slices = {}, set(), [], {}
    for row in rows:
        g, p = row["group_id"], row["pair_id"]
        if (g, p) in seen:
            raise ValueError("duplicate_pair")
        seen.add((g, p))
        a, b = row.get("parent"), row.get("candidate")
        if a is None or b is None:
            failures.append({"group_id": g, "pair_id": p, "reason": row.get("reason", "missing")})
            continue
        if any(type(s) not in (int, float) or not isfinite(s) for s in (a, b)):
            raise ValueError("invalid_pair_score")
        groups.setdefault(g, []).append(b - a)
        for field in ("bucket", "combination"):
            label = row.get(field, "unknown")
            slices.setdefault((field, label), {}).setdefault(g, []).append(b - a)
    means = {k: mean(sorted(v)) for k, v in sorted(groups.items())}
    diffs = list(means.values())
    rng = Random(seed)
    distribution = (sorted(mean(rng.choices(diffs, k=len(diffs))) for _ in range(repetitions))
                    if len(diffs) >= 2 else [])
    return {
        "primary_paired_difference": mean(diffs) if diffs else None,
        "group_differences": means, "eligible_groups": len(diffs),
        "total_groups": len({r["group_id"] for r in rows}), "pairs_seen": len(rows),
        "pairs_complete": sum(map(len, groups.values())), "failures": failures,
        "seed": seed, "bootstrap_repetitions": repetitions,
        "paired_95ci": [_percentile(distribution, q) for q in (.025, .975)]
        if distribution else None,
        "slices": [
            {"field": k[0], "value": k[1], "groups": len(v),
             "paired_difference": mean(mean(y) for y in v.values())}
            for k, v in sorted(slices.items())
        ],
    }


def independent(frozen, candidate, rows, manifest, *, receipt, mode="simulation"):
    """Scorer-side only; test split identity and exclusions come from the registry."""
    if not receipt or digest({k: v for k, v in frozen.items()
                              if k != "registration_digest"}) != receipt:
        raise ValueError("registration_changed")
    if frozen["registration_digest"] != receipt or digest(candidate) != frozen["candidate_digest"]:
        raise ValueError("candidate_changed")
    reg = frozen["registration"]
    if reg["test_split_digest"] != manifest["split_digest"] or manifest["split_digest"] != digest(
        {k: v for k, v in manifest.items() if k != "split_digest"}
    ):
        raise ValueError("split_changed")
    if mode not in {"simulation", "independent"}:
        raise ValueError("invalid_mode")
    rows = list(rows)
    expected = set()
    for cid, split in manifest["case_to_split"].items():
        if split == "test":
            expected.add(manifest["case_to_group"][cid])
    # Screening validation/gold rows are never re-labelled as held-out test data.
    for r in rows:
        c = r["case_id"]
        if (manifest["case_to_split"].get(c) != "test"
                or r["group_id"] != manifest["case_to_group"][c]):
            raise ValueError("not_registered_test_group")
        if mode == "independent" and r.get("source") != "independent":
            raise ValueError("simulation_is_not_independent")
    result = paired(rows, seed=reg["seed"], repetitions=reg["repetitions"])
    result["missing_registered_groups"] = sorted(expected - set(result["group_differences"]))
    result["mode"] = mode
    result["unverified_source_cases"] = sorted({
        r["case_id"] for r in rows if manifest.get("case_sources", {}).get(r["case_id"])
        in (None, "unknown", "fixture", "synthetic", "manual", "stub", "simulated")
    })
    interval = result["paired_95ci"]
    if mode == "simulation":
        decision = "simulation_only"
    elif any(r.get("severe_error") is True for r in rows):
        decision = "retain_parent"
    elif (result["eligible_groups"] < reg["min_groups"] or result["missing_registered_groups"]
          or result["failures"] or result["unverified_source_cases"] or interval is None
          or not all(type(r.get("severe_error")) is bool for r in rows)):
        decision = "insufficient_evidence"
    elif interval[1] < reg["noninferiority_margin"]:
        decision = "retain_parent"
    elif interval[0] > 0:
        decision = "eligible_for_human_review"
    else:
        decision = "continue_observation"
    result["decision"] = decision
    result["release_authorized"] = False
    return result


def retest_status(frozen, *, round_index, game_build, role, model_version, previous, current):
    """Old cases are paired for retention, never counted as fresh independent tests."""
    reg = frozen["registration"]
    if (game_build, role, model_version) != (reg["game_build"], reg["role"], reg["model_version"]):
        return {"state": "blocked", "reason": "changed_context_revalidate"}
    if round_index not in (2, 5):
        return {"state": "not_run", "reason": "not_prespecified_retest_round"}
    if not previous or not current or previous.keys() != current.keys():
        return {"state": "blocked", "reason": "missing_paired_old_groups"}
    rows = [{"group_id": g, "pair_id": g, "parent": v, "candidate": current[g]}
            for g, v in previous.items()]
    report = paired(rows, seed=reg["seed"], repetitions=reg["repetitions"])
    regressed = [g for g, change in report["group_differences"].items() if change < 0]
    return {"state": "pass", "kind": "retention_only", "stats": report,
            "regressed_groups": regressed, "release_authorized": False,
            "decision": "review_regressions" if regressed else "no_regression_observed"}
