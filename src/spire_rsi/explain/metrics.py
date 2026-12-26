"""Case-level scores and their actual denominators, separate from policy changes."""
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import combinations
from math import ceil, isfinite
from statistics import mean, median

from .blind import verify_lock

TIE = Decimal("0.3")


def _dec(x):
    if type(x) not in (int, float):
        raise ValueError("non_finite_or_non_numeric_score")
    try:
        finite = isfinite(x)
    except OverflowError:
        finite = False
    if not finite:
        raise ValueError("non_finite_or_non_numeric_score")
    return Decimal(str(x))


def score(prediction, teacher, mapping, policy=None):
    """Score a sealed short-ID prediction against a separately revealed teacher."""
    policy = policy or {}
    verify_lock(prediction, mapping, policy.get("pinned_digest"))
    if teacher.get("case_id") != mapping["case_id"]:
        raise ValueError("teacher_case_mismatch")
    ids = mapping["by_id"]
    allowed = teacher.get("allowed_keys")
    if (not isinstance(allowed, list) or len(allowed) != len(set(allowed))
            or not set(allowed) <= set(ids.values())):
        raise ValueError("invalid_legal_mapping")
    banned = teacher.get("banned") or {}
    if not isinstance(banned, dict | list):
        raise ValueError("invalid_banned")
    banned = [s.get("action_key") if isinstance(s, dict) else s for s in banned]
    if not all(isinstance(k, str) for k in banned) or len(banned) != len(set(banned)):
        raise ValueError("invalid_banned")
    public = set(ids.values())
    # Batch A scorer maps predate the optional full (including illegal) registry.
    all_keys = set(mapping.get("all_keys", ids.values()))
    legal = set(allowed)
    if set(banned) - all_keys or legal != public - set(banned):
        raise ValueError("teacher_legal_set_mismatch")
    ordered = teacher.get("ordered_keys")
    if ordered is not None and (
        not isinstance(ordered, list) or not all(isinstance(k, str) for k in ordered)
        or len(ordered) != len(set(ordered)) or set(ordered) - all_keys
        or legal - set(ordered)
    ):
        raise ValueError("teacher_order_mismatch")
    forced = teacher.get("forced_key")
    top = teacher.get("top_key")
    if (top is not None and top not in legal) or (forced is not None and forced != top):
        raise ValueError("invalid_teacher_top")
    if (top is not None and ordered is not None and forced is None
            and next((k for k in ordered if k in legal), None) != top):
        raise ValueError("teacher_order_top_mismatch")
    pred = [ids[i] for i in prediction["ordered_prediction"]]
    ties = {ids[i] for i in prediction["tie_keys"]}
    valid = (prediction["valid"] and not prediction["abstain"]
             and set(pred) <= legal and ties <= legal)
    pred = pred if valid else []
    first = pred[0] if pred else None
    scores = teacher.get("scores")
    if isinstance(scores, dict) and scores.keys() - all_keys:
        raise ValueError("scores_unknown_action")
    comparable = (
        # W3 imports declare score_type; legacy hand-written fixtures use score_kind
        # or omit both. An explicit null, unknown kind or conflicting alias is not a logit.
        all(teacher[k] == "logit" for k in ("score_type", "score_kind") if k in teacher)
        and teacher.get("same_scale", True) is True
        and (teacher.get("score_scale") is None or isinstance(teacher["score_scale"], str))
    )
    known = top is not None and teacher.get("top_confirmed", True)
    n = len(legal)
    r = {
        "schema": "ex.score/1", "case_id": teacher["case_id"],
        "prediction_digest": prediction["prediction_digest"], "n_legal": n,
        "prediction_valid": bool(valid), "abstain": prediction["abstain"],
        "strict_hit": int(valid and first == top) if known and n >= 2 else None,
        "top2": int(top in pred[:2]) if known and n >= 3 else None,
        "margin": None, "stratum": None, "regret": None, "tie_hit": None, "tie_f1": None,
        "pair_correct": 0, "pair_compared": 0, "pair_total": 0, "true_ties": None,
        "skip_case": known and top in policy.get("skip_keys", mapping.get("skip_keys", [])),
        "scene": policy.get("scene"), "version": policy.get("version"),
        "model": policy.get("model"),
    }
    if not known:
        reason = "unconfirmed_top"
    elif n < 2:
        reason = "single_legal"
    elif forced is not None:
        reason = "forced"
    elif teacher.get("guard_rewritten") or teacher.get("guard_changed"):
        reason = "guard_rewrite"
    elif not comparable:
        reason = "incomparable_scale"
    elif not isinstance(scores, dict) or any(scores.get(k) is None for k in legal):
        reason = "missing_scores"
    else:
        reason = None
    if reason:
        r["stratum"] = reason
        return r
    values = {k: scores[k].get("logit") if isinstance(scores[k], dict) else scores[k]
              for k in legal}
    if any(v is None for v in values.values()):
        r["stratum"] = "missing_scores"
        return r
    try:
        z = {k: _dec(v) for k, v in values.items()}
    except ValueError:
        r["stratum"] = "invalid_scores"
        return r
    if not isfinite(float(max(z.values()) - min(z.values()))):
        r["stratum"] = "unrepresentable_gap"
        return r
    topz, second = sorted(z.values(), reverse=True)[:2]
    if z[top] != topz:
        r["stratum"] = "top_argmax_conflict"
        return r
    if ordered is not None:
        display = [k for k in ordered if k in legal]
        if any(z[a] < z[b] for a, b in zip(display, display[1:], strict=False)):
            r["stratum"] = "order_score_conflict"
            return r
    margin = topz - second
    true_ties = {k for k, v in z.items() if topz - v < TIE}
    r.update(
        stratum="near_tie" if margin < TIE else "medium" if margin < 1 else "strong",
        margin=float(margin), regret=float(topz - z[first]) if valid else None,
        true_ties=sorted(true_ties), tie_hit=int(valid and first in true_ties),
        tie_f1=(2 * len(ties & true_ties) / (len(ties) + len(true_ties))) if valid else 0.0,
    )
    idx = {k: i for i, k in enumerate(pred)}
    for a, b in combinations(sorted(legal), 2):
        if abs(z[a] - z[b]) < TIE:
            continue
        r["pair_total"] += 1
        if a in idx and b in idx:
            r["pair_compared"] += 1
            r["pair_correct"] += int((idx[a] < idx[b]) == (z[a] > z[b]))
    return r


def _rate(xs):
    return {"n": len(xs), "value": mean(xs) if xs else None}


def _regret(xs):
    return {"n": len(xs), "mean": mean(xs) if xs else None,
            "median": median(xs) if xs else None,
            "p90_nearest_rank": sorted(xs)[ceil(.9 * len(xs)) - 1] if xs else None}


def aggregate(rows):
    """Invalid replies and abstentions retain their denominator when the top is known."""
    rows = list(rows)

    def known(k):
        return [r[k] for r in rows if r[k] is not None]

    ct = sum(r["pair_total"] for r in rows)
    coverage = sum(r["pair_compared"] for r in rows)
    strata = Counter(r["stratum"] for r in rows)
    valid = sum(int(r["prediction_valid"]) for r in rows)
    by_slice = defaultdict(list)
    for r in rows:
        by_slice[(r["model"], r["version"], r["scene"])].append(r)
    scene_acc = defaultdict(list)
    for r in rows:
        if r["strict_hit"] is not None:
            scene_acc[r["scene"]].append(r["strict_hit"])
    return {
        "case_count": len(rows), "valid_prediction_count": valid,
        "prediction_coverage": valid / len(rows) if rows else None,
        "strict_acc1": _rate(known("strict_hit")), "top2": _rate(known("top2")),
        "scene_macro_acc1": _rate([mean(v) for v in scene_acc.values()]),
        "skip_recall": _rate([r["strict_hit"] for r in rows
                              if r["skip_case"] and r["strict_hit"] is not None]),
        "tie_hit": _rate(known("tie_hit")), "tie_f1": _rate(known("tie_f1")),
        "pair_agreement": sum(r["pair_correct"] for r in rows) / ct if ct else None,
        "pair_coverage": coverage / ct if ct else None, "pair_total": ct,
        "regret": _regret(known("regret")), "regret_total": len(rows),
        "regret_coverage": len(known("regret")) / len(rows) if rows else None,
        "regret_slices": [
            {"model": k[0], "version": k[1], "scene": k[2], "total": len(items),
             **_regret([r["regret"] for r in items if r["regret"] is not None])}
            for k, items in by_slice.items()
        ],
        "exclusions_and_buckets": dict(strata),
    }


def common_regret(parent, candidate):
    def index(rows):
        ix = {}
        for row in rows:
            k = row["case_id"]
            if k in ix:
                raise ValueError("duplicate_case")
            ix[k] = row.get("regret")
        return ix

    a, b = index(parent), index(candidate)
    common = sorted(k for k in a.keys() & b.keys() if a[k] is not None and b[k] is not None)
    return {"common_cases": common, "common_n": len(common), "union_n": len(a.keys() | b.keys()),
            "parent": _regret([a[k] for k in common]), "candidate": _regret([b[k] for k in common]),
            "candidate_missing_parent_eligible": sorted(
                k for k in a if a[k] is not None and b.get(k) is None
            )}


def calibrate_direction(repeats, *, fingerprint, evaluation_groups):
    """Compute a conservative empirical gap-noise band on disjoint repeat groups.

    This is the largest within-group range in the nominated pair's gap, not a
    confidence bound and not evidence that an untested score is invariant.
    """
    eval_groups = set(evaluation_groups)
    groups = set()
    ranges = []
    for r in repeats:
        group = r["group_id"]
        if group in eval_groups or group in groups:
            raise ValueError("calibration_group_overlap")
        if not group or not fingerprint or r.get("fingerprint") != fingerprint:
            raise ValueError("calibration_fingerprint_mismatch")
        groups.add(group)
        pair = r["pair"]
        if len(pair) != 2 or pair[0] == pair[1] or len(r["scores"]) < 2:
            raise ValueError("need_repeated_same_pair")
        gaps = [_dec(z[pair[0]]) - _dec(z[pair[1]]) for z in r["scores"]]
        ranges.append(max(gaps) - min(gaps))
    if not ranges:
        raise ValueError("empty_calibration")
    return {"independent": True, "fingerprint": fingerprint, "groups": sorted(groups),
            "error_band": float(max(ranges)), "estimator": "maximum_repeat_gap_range"}


def direction_record(before, after, pair, calibration, fingerprint):
    """Compare the same ordered (left,right) pair on the original logit scale."""
    if (not calibration.get("independent") or calibration.get("fingerprint") != fingerprint
            or not fingerprint):
        raise ValueError("unmatched_independent_calibration")
    band = _dec(calibration["error_band"])
    if band < 0 or len(pair) != 2 or pair[0] == pair[1]:
        raise ValueError("invalid_pair_or_band")
    a, b = pair
    delta = (_dec(after[a]) - _dec(after[b])) - (_dec(before[a]) - _dec(before[b]))
    return {"delta_gap": float(delta), "direction": (
        "same" if abs(delta) <= band else "up" if delta > 0 else "down"
    ), "fingerprint": fingerprint, "error_band": float(band)}


def direction_scores(records):
    """Missing predictions count as misses; unavailable ground truth is not scored."""
    records = list(records)
    classes = ("up", "same", "down")
    known = [r for r in records if r.get("actual") in classes]
    detail = {}
    for c in classes:
        tp = sum(r.get("predicted") == c and r["actual"] == c for r in known)
        support = sum(r["actual"] == c for r in known)
        predicted = sum(r.get("predicted") == c for r in known)
        detail[c] = {"support": support, "predicted": predicted,
                     "f1": 2 * tp / (support + predicted) if support else None}
    yes = [r for r in records if r.get("actual_flip") is True]
    no = [r for r in records if r.get("actual_flip") is False]
    return {"classes": detail, "total": len(records), "with_direction": len(known),
            "direction_coverage": _rate([int(r.get("predicted") in classes) for r in known]),
            "macro_f1": mean(x["f1"] for x in detail.values())
            if all(x["support"] for x in detail.values()) else None,
            "missing_classes": [c for c in classes if not detail[c]["support"]],
            "flip_recall": _rate([int(r.get("predicted_flip") is True) for r in yes]),
            "unflipped_false_positive": _rate([int(r.get("predicted_flip") is True) for r in no]),
            "flip_prediction_coverage": _rate([int(type(r.get("predicted_flip")) is bool)
                                               for r in yes + no])}
