"""Partition *related groups*, never individual paraphrases or raw seeds."""

from collections import Counter, defaultdict
from hashlib import sha256
from json import dumps
from random import Random

SPLITS = ("dev", "validation", "test")
GROUP_FIELDS = (
    "run_group", "seed_group", "template_group", "screen_group", "near_group",
    "base_group", "variant_group", "source_group",
)
DEV_KINDS = {"dev", "demonstration", "prototype", "seed11", "fixture", "synthetic"}
GOLD_KINDS = {"gold", "judge_gold"}


def digest(value):
    data = dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return sha256(data.encode()).hexdigest()


def public_signature(case):
    """Hash a whitelist projection, invariant to nonce, labels and display order.

    Callers must use W1's public case, not a private bundle. Reordering applies
    only to semantically unordered collections, never to coordinates or paths.
    Feature tokens represent semantic values, not repeated generic field names.
    """
    from .blind import make_question

    # The stable-domain nonce never leaves the scheduler. Even a well-formed text
    # import must pass the blind projection before it can influence a split.
    case, _ = make_question(case, "internal-signature-only")
    top = ("game_build", "scene", "role", "act", "floor", "ascension", "player", "deck",
           "map", "inventory", "selection", "actions", "scene_context")
    strip = {"label", "labels", "names", "effect", "reason", "fact_id", "source_digest",
             "action_key", "row_index", "session_id", "timestamp", "title", "description"}
    unordered = {"actions", "cards", "counts", "nodes", "edges", "relics", "potions",
                 "modifiers", "upgrade_targets"}
    features = set()

    def prepare(v, path):
        if isinstance(v, dict):
            return {k: prepare(w, (*path, k)) for k, w in v.items()
                    if k not in strip and not (k == "id" and path[:1] == ("actions",))
                    and not (k == "source" and "status" in v)}
        if isinstance(v, list):
            entries = [prepare(w, (*path, "*")) for w in v]
            if path[-1] in unordered:
                return sorted(entries, key=digest)
            return entries
        return v

    projected = {k: prepare(case[k], (k,)) for k in top if k in case}
    if not projected.get("scene") or not projected.get("actions"):
        raise ValueError("insufficient_public_projection")

    def add(path, v):
        if isinstance(v, dict):
            for k, w in v.items():
                if k not in {"status", "schema"}:
                    add((*path, k), w)
        elif isinstance(v, list):
            for i, w in enumerate(v):
                if path[-1] in unordered:
                    # Entity-level tokens preserve combinations (target plus action etc).
                    features.add(digest([path, w]))
                else:
                    add((*path, i), w)
        elif v is not None:
            features.add(digest([path, v]))

    add(("public",), projected)
    return {"public_fingerprint": digest(projected), "public_features": sorted(features)}


def partition(groups, plan=None):
    """Trusted group registry in; restricted JSON split manifest out.

    Each row supplies case_id and at least one opaque linkage projected by the
    scheduler. Untrusted or unknown provenance is dev-only. Identical public
    fingerprints and caller-declared near duplicate clusters join transitively.
    A public_fingerprint is a digest of a normalized, ID-free public screen.
    """
    plan = plan or {}
    targets = dict(plan.get("targets", {"dev": 48, "validation": 24, "test": 24}))
    if set(targets) != set(SPLITS) or any(type(n) is not int or n < 0 for n in targets.values()):
        raise ValueError("invalid_targets")
    rows = {}
    parent = {}
    owners = {}
    reserved = set(plan.get("sealed_groups", ()))

    def root(i):
        while i != parent[i]:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def join(a, b):
        a, b = root(a), root(b)
        parent[max(a, b)] = min(a, b)

    for row in groups:
        if isinstance(row, dict) and "public_case" in row:
            sig = public_signature(row["public_case"])
            if row["case_id"] != row["public_case"]["case_id"] or any(
                k in row and row[k] != v for k, v in sig.items()
            ):
                raise ValueError("public_group_signature_mismatch")
            row = {**row, **sig}
        if not isinstance(row, dict) or any(k in row for k in ("seed", "test_index", "raw_seed")):
            raise ValueError("raw_scheduler_data")
        i = row["case_id"]
        if not isinstance(i, str) or not i or i in rows:
            raise ValueError("invalid_or_duplicate_case")
        if row.keys() & {"diagnostic_seeds", "meta_train", "meta_val", "test_seeds",
                          "seed_range", "sealed_index", "seeds", "splits"}:
            raise ValueError("main_split_registry_forbidden")
        if row.get("arm", "EX") != "EX" or row.get("main_sealed"):
            raise ValueError("main_split_forbidden")
        rows[i], parent[i] = row, i
        links = [(k, row[k]) for k in (*GROUP_FIELDS, "public_fingerprint") if row.get(k)]
        if not links:
            raise ValueError("missing_group_provenance")
        for k, v in links:
            if not isinstance(v, str) or v in reserved:
                raise ValueError("sealed_or_invalid_group")
            prior = owners.setdefault((k, v), i)
            join(prior, i)
    # Optional scheduler-generated public feature sets (no private payload or text).
    # Compare unique fingerprints, by Jaccard, before any assignment. This is a
    # conservative pilot detector: missing features do not establish independence.
    near = []
    threshold = plan.get("near_threshold", .9)
    if type(threshold) not in (int, float) or not 0 < threshold <= 1:
        raise ValueError("invalid_near_threshold")
    for i, row in sorted(rows.items()):
        f = row.get("public_features")
        if f is not None:
            if not isinstance(f, list) or not f or not all(isinstance(v, str) and v for v in f):
                raise ValueError("invalid_public_features")
            features = set(f)
            for j, fs in near:
                if len(features & fs) / len(features | fs) >= threshold:
                    join(i, j)
            near.append((i, features))
    for i, row in rows.items():
        for j in row.get("related_cases", ()):
            if j not in rows:
                raise ValueError("unknown_related_case")
            join(i, j)
    sets = defaultdict(list)
    for i in sorted(rows):
        sets[root(i)].append(i)
    counts = {s: 0 for s in (*SPLITS, "gold", "unused")}
    cases, memberships, group_splits, exclusions = {}, {}, {}, {}
    strata = defaultdict(Counter)
    components = []
    for members in sets.values():
        kinds = {rows[i].get("kind", "unknown") for i in members}
        if kinds & GOLD_KINDS and (kinds - GOLD_KINDS):
            raise ValueError("gold_group_contaminated")
        fixed = "gold" if kinds <= GOLD_KINDS else None
        if not fixed and (kinds != {"independent"} or any(
            rows[i].get("dev_only") or rows[i].get("is_seed11")
            or rows[i].get("source") in {"synthetic", "fixture", "gold", "manual", "prototype"}
            or (str(rows[i].get("prototype") or i).upper() in {
                *(f"T{j}" for j in range(1, 6)), *(f"P{j}" for j in range(1, 9))
            }) for i in members
        )):
            fixed = "dev"
        group = digest(["ex.group/1", members])[:24]
        scenes = sorted({str(rows[i].get("scene", "unknown")) for i in members})
        components.append((group, members, fixed, scenes))
    # Fixed development groups occupy their target slots before independent sampling.
    components.sort()
    Random(plan.get("randomization", 0)).shuffle(components)
    components.sort(key=lambda c: c[2] is None)
    for group, members, fixed, scenes in components:
        free = [s for s in SPLITS if counts[s] < targets[s]]
        if fixed:
            split = fixed
        elif free:
            split = min(free, key=lambda s: (
                sum(strata[s][scene] for scene in scenes) / targets[s], counts[s] / targets[s]
            ))
        else:
            split = "unused"
        counts[split] += 1
        strata[split].update(scenes)
        group_splits[group] = split
        for i in members:
            memberships[i], cases[i], exclusions[i] = group, split, list(members)
    manifest = {
        "schema": "ex.split/1", "case_to_group": memberships, "case_to_split": cases,
        "group_splits": group_splits, "group_counts": counts, "case_count": len(rows),
        "case_counts": dict(Counter(cases.values())), "targets": targets,
        "deficits": {s: max(0, targets[s] - counts[s]) for s in SPLITS},
        "sources": dict(Counter(str(row.get("source", "unknown")) for row in rows.values())),
        "case_sources": {cid: str(row.get("source", "unknown")) for cid, row in rows.items()},
        "retrieval_exclusions": exclusions, "strata": dict(strata),
    }
    manifest["split_digest"] = digest(manifest)
    return manifest
