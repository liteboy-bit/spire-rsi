"""Round-two scheduler/auditor. None of these reports is a model request.

Only public projections enter similarity. Run/session tokens are used for local
equality checks, never copied into the report. Groups are development strata;
disjoint observed tokens do not prove independent games or held-out samples.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from itertools import combinations
from typing import Any

from .records import loads

_ROLES = {"primary", "alternate", "diagnostic"}
_UNKNOWN = {"", "unknown", "unavailable", "not_recorded", "none", "null"}
_PRIVATE = {
    "run", "run_id", "run_token", "session", "session_id", "session_token", "public_hash",
    "seed", "rng", "rng_state", "draw_order", "future_draws", "original_row", "shadow_row",
    "actual_row", "actual_action", "override_type", "pwin", "prob", "logit", "delta_logit",
    "logits", "scores", "source_digest", "group_id", "policy_key", "source_path", "file_path",
    "filename", "record_digest", "mapping_digest", "prediction_digest", "api_key", "authorization",
    "secret", "restricted", "frame_payload", "source_file", "run_path", "raw_row", "row_to_key",
}
_PRIVATE_TEXT = re.compile(
    r"(?<![a-z0-9])(?:ak_[a-f0-9]{12,}|[a-f0-9]{24,}|[a-f0-9]{8}-[a-f0-9]{4}-"
    r"[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12})(?![a-z0-9])|"
    r"(?<![a-z])[a-z]:[\\/]|\\\\[^\\]+\\|(?:/home/|/Users/|/workspace/)|"
    r"\brun_[\w-]+\.jsonl\b|"
    r"\b(?:session(?:_id|_token)?|run_id|public_hash|source_digest|shadow_row|actual_row|"
    r"original_row|pwin|delta_logit|logits?|api_key|authorization)\s*['\"]?\s*[:=]",
    re.I,
)
_DOMAIN = ("role", "scene", "act", "ascension")
_JSONERR = (TypeError, ValueError, KeyError)
_NUM = re.compile(r"(?:分差|差距|logit)\s*(?:仅|为|是|=|:|：)?\s*[+-]?\d", re.I)
_ROUTE = re.compile(r"第\s*[0-9一二三四五六七八九十]+\s*层.{0,12}(?:问号|精英|火堆|商店)")


def _present(v):
    return isinstance(v, str) and v.strip().casefold() not in _UNKNOWN


def _public_features(case):
    """Multisets preserve copies and distinct options. Do not use ranking, IDs or labels."""
    if not isinstance(case, dict) or not _present(case.get("case_id")):
        raise ValueError("expected_public_case")
    features = Counter()

    def add(key, value, n=1):
        if value is not None:
            v = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
            features[(key, v)] += n

    player = case.get("player") or {}
    for k in ("hp", "max_hp", "gold"):
        add("player." + k, player.get(k))
    add("floor", case.get("floor"))
    context = case.get("scene_context") or {}
    for k in ("mode", "room", "boss", "second_boss", "event", "ancient_event",
              "act_floor", "map_position"):
        add("scene." + k, context.get(k))
    deck = case.get("deck") or {}
    cards = deck.get("counts") or deck.get("cards", [])
    total = 0
    for c in cards:
        n = c.get("quantity", c.get("count", 1))
        if type(n) is not int or n < 1 or not _present(c.get("canonical_id")):
            raise ValueError("invalid_projected_deck")
        total += n
        add("card", [c["canonical_id"], c.get("upgrade"), c.get("modifiers", []),
                     c.get("modifier_amounts", [])], n)
    for kind in ("relics", "potions"):
        for item in (case.get("inventory") or {}).get(kind, []):
            add(kind, item.get("canonical_id"))
    actions = case.get("actions", [])
    for a in actions:
        if type(a.get("legal")) is not bool:
            raise ValueError("unknown_action_legality")
        if a["legal"]:
            target = a.get("target")
            if isinstance(target, dict):
                target = target.get("canonical_id")
            add("action", [a.get("verb"), a.get("source"), target, a.get("upgrade"),
                           a.get("slot"), a.get("position"), a.get("cost")])
    domain = tuple(case.get(k) for k in _DOMAIN)
    enough = (
        all(v is not None for v in domain) and deck.get("status") == "complete"
        and total > 0 and total == deck.get("total")
        and sum(a["legal"] for a in actions) >= 2 and player.get("hp") is not None
    )
    return domain, features, enough


def group_history(rows, *, near_threshold=0.9):
    """Link by observed session, run or near-duplicate public state before selecting screens.

    Each row: case, run_token, session_token, purpose (primary/diagnostic/alternate),
    priority. At most one primary per connected component. Alternate/diagnostic
    screens never top up the denominator. Missing provenance blocks that component.
    """
    if type(near_threshold) not in (int, float) or not 0 < near_threshold <= 1:
        raise ValueError("invalid_near_threshold")
    keyed, features = {}, {}
    for r in rows:
        c = r["case"]
        cid = c["case_id"]
        if r.get("purpose") not in _ROLES or type(r.get("priority")) is not int:
            raise ValueError("unregistered_sample_purpose")
        if cid in keyed or not _present(cid):
            raise ValueError("duplicate_or_invalid_case")
        features[cid] = _public_features(c)
        keyed[cid] = r
    parents = {c: c for c in keyed}

    def root(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    pairs = []
    for a, b in combinations(sorted(keyed), 2):
        ra, rb = keyed[a], keyed[b]
        reasons = []
        links = (("session_token", "same_session_conservative"), ("run_token", "same_run"))
        for k, reason in links:
            if _present(ra.get(k)) and ra[k] == rb.get(k):
                reasons.append(reason)
        da, fa, enough_a = features[a]
        db, fb, enough_b = features[b]
        sim = None
        if da == db and enough_a and enough_b:
            sim = sum((fa & fb).values()) / sum((fa | fb).values())
            if sim >= near_threshold:
                reasons.append("near_duplicate_public_projection")
        if reasons:
            pa, pb = root(a), root(b)
            parents[max(pa, pb)] = min(pa, pb)
        pairs.append({"cases": [a, b], "link_reasons": reasons, "near_similarity": sim,
                      "near_comparison": "eligible" if sim is not None else "domain_or_support"})
    components = defaultdict(list)
    for cid in keyed:
        components[root(cid)].append(cid)
    def order(cid):
        return keyed[cid]["priority"], cid

    groups, primary, decisions = [], [], []
    def group_order(members):
        reps = [m for m in members if keyed[m]["purpose"] == "primary"]
        return (not reps, min(map(order, reps or members)))

    for i, members in enumerate(sorted(components.values(), key=group_order), 1):
        gid = f"dev_group_{i:02d}"
        members.sort(key=order)
        candidates = [c for c in members if keyed[c]["purpose"] == "primary"]
        known = all(_present(keyed[c].get("run_token")) and
                    _present(keyed[c].get("session_token")) for c in members)
        selected = candidates[0] if candidates and known else None
        if selected:
            primary.append(selected)
        groups.append({"group_id": gid, "members": members, "selected_case": selected,
                       "provenance_complete": known, "split": "dev"})
        for cid in members:
            purpose = keyed[cid]["purpose"]
            if not known:
                reason = "missing_provenance"
            elif cid == selected:
                reason = "primary_development_screen"
            else:
                reason = {"diagnostic": "related_diagnostic_not_independent",
                          "alternate": "alternate_not_additional",
                          "primary": "already_represented_group"}[purpose]
            decisions.append({"case_id": cid, "group_id": gid, "purpose": purpose,
                              "counted": cid == selected, "reason": reason})
    return {
        "schema": "ex.history_groups/1", "scope": "development_candidates_only",
        "history_screen_count": len(keyed), "candidate_group_count": len(primary),
        "component_count": len(groups), "primary_case_ids": primary, "groups": groups,
        "decisions": decisions, "pair_checks": pairs, "near_threshold": near_threshold,
        "real_independent_eval_groups": 0, "real_answer_count": 0,
        "limitation": "Observed disjoint linkage is not proof of statistical independence.",
    }


def group_import(cases, index, *, near_threshold=.9):
    """Join only by case_id. Selection does not use teachers, scores, or future screens."""
    if not isinstance(cases, list) or not isinstance(index, list):
        raise ValueError("expected_import_arrays")
    by_id = {c["case_id"]: c for c in cases}
    incoming = {r["case_id"] for r in index}
    if len(by_id) != len(cases) or len(incoming) != len(index) or set(by_id) != incoming:
        raise ValueError("missing_or_duplicate_import_case")
    return group_history(
        [{**{k: r.get(k) for k in ("purpose", "priority", "run_token", "session_token")},
          "case": by_id[r["case_id"]]} for r in index], near_threshold=near_threshold,
    )


def audit_wire(messages, *, forbidden_values=()):
    """Diagnostic veto on the exact message contents. NOT a replacement for allowlist projection.

    A producer must build requests from a public allowlist, never by redacting an
    arbitrary log. Supplied private strings are searched but never echoed in a result.
    """
    issues = set()
    secrets = tuple(v for v in forbidden_values if isinstance(v, str) and len(v) >= 4)

    def scan(v, depth=0):
        if depth > 60:
            issues.add("excessive_nesting")
        elif isinstance(v, str):
            if any(t in v for t in secrets):
                issues.add("private_source_token")
            if _PRIVATE_TEXT.search(v):
                issues.add("private_reference_or_score")
            if v.lstrip().startswith(("{", "[")):
                try:
                    parsed = loads(v)
                except _JSONERR:
                    issues.add("invalid_embedded_json")
                else:
                    scan(parsed, depth + 1)
        elif isinstance(v, dict):
            for k, value in v.items():
                if not isinstance(k, str) or k.casefold() in _PRIVATE:
                    issues.add("restricted_field")
                scan(value, depth + 1)
        elif isinstance(v, list):
            for value in v:
                scan(value, depth + 1)
        elif isinstance(v, float) and not math.isfinite(v):
            issues.add("nonfinite")
        elif v is not None and not isinstance(v, int | float | bool):
            issues.add("not_json")

    if not isinstance(messages, list) or not messages:
        issues.add("missing_messages")
    else:
        for msg in messages:
            if not isinstance(msg, dict) or set(msg) != {"role", "content"} or (
                msg["role"] not in {"system", "user", "assistant"}
                or not isinstance(msg["content"], str) or not msg["content"]
            ):
                issues.add("invalid_message_envelope")
            else:
                scan(msg["content"])
    return {"schema": "ex.wire_audit/1", "status": "fail" if issues else "pass",
            "issues": sorted(issues), "scope": "message_content_only"}


def review_answers(case, ex0=None, ex2=None, *, mode="compare", original_key=None,
                   comparable_logits=False):
    """Retain actual visible text and a conservative comparison; never generate answers."""
    cid = case["case_id"]
    if mode not in ("quick", "compare"):
        raise ValueError("unknown_review_mode")
    result: dict[str, Any] = {
        "schema": "ex.history_answer_review/1", "case_id": cid, "mode": mode,
        "semantic_status": "unknown", "status": "blocked", "real_answer_count": 0,
        "texts": {}, "new_clauses": [], "removed_clauses": [], "flags": [],
        "fact_checks": {
            k: "manual_review_required" for k in ("deck", "hp", "energy", "map", "legal_actions")
        },
    }
    flags = set()
    for arm, answer in (("EX0", ex0), ("EX2-manual", ex2)):
        if answer is None:
            continue
        if answer.get("case_id") != cid or answer.get("mode") != mode or answer.get("arm") != arm:
            raise ValueError("wrong_case_mode_or_arm")
        if answer.get("response_source") != "real_model" or answer.get("status") != "pass":
            flags.add("not_completed_real_model_answer")
            continue
        text = answer.get("text")
        if not isinstance(text, str) or not text.strip():
            flags.add("missing_visible_text")
            continue
        result["texts"][arm] = text
        result["real_answer_count"] += 1
        if original_key is not None and answer.get("recommendation") != original_key:
            flags.add("unconfirmed_or_changed_recommendation")
        legal = {a["action_key"] for a in case["actions"] if a.get("legal") is True}
        if any(c.get("action_key") not in legal for c in answer.get("comparisons", [])):
            flags.add("comparison_outside_legal_set")
        if not comparable_logits and (_NUM.search(text) or "近并列" in text):
            flags.add("check_margin_claim_no_comparable_logits")
        if (case.get("map") or {}).get("status") != "complete" and _ROUTE.search(text):
            flags.add("check_route_claim_map_incomplete")
        if "跳过" in text and not any(
            a.get("legal") is True and a.get("verb") == "SKIP" for a in case["actions"]
        ):
            flags.add("check_mention_of_unavailable_skip")
    if result["real_answer_count"] == 2:
        old, new = result["texts"]["EX0"], result["texts"]["EX2-manual"]
        def clauses(t):
            return [s.strip() for s in re.split(r"[。！？；\n]+", t) if s.strip()]

        a, b = clauses(old), clauses(new)
        result["new_clauses"] = [s for s in b if s not in a]
        result["removed_clauses"] = [s for s in a if s not in b]
        result["difference"] = (
            "identical" if old == new else "append_only" if new.startswith(old)
            else "changed_text_requires_fact_review"
        )
        result["status"] = "requires_human_review"
    else:
        result["reason"] = "paired_real_responses_unavailable"
    result["flags"] = sorted(flags)
    return result
