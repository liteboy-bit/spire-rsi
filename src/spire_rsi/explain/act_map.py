"""Reachability over the *public* directed map only. Never join rewards from different paths."""
from __future__ import annotations

from .entities import code, entity, number
from .records import error


def project_map(raw):
    status = raw.get("status", "partial")
    reason = code(raw.get("reason") or "incomplete_graph", "map.reason", optional=False)
    if status not in {"complete", "partial", "unknown", "not_applicable"}:
        error("map.status", "unknown_state")
    nodes = {}
    for n in raw.get("nodes", []):
        k = code(n.get("id"), "map.nodes.id", optional=False)
        if k in nodes:
            error("map.nodes", "duplicate_node")
        nodes[k] = {"id": k, "row": number(n.get("row"), "map.row", optional=False),
                    "col": number(n.get("col"), "map.col", optional=False),
                    "kind": code("QUESTION" if n.get("kind") == "?" else n.get("kind"),
                                 "map.kind", optional=False)}
    nxt = {k: [] for k in nodes}
    edges = []
    for e in raw.get("edges", []):
        if not isinstance(e, list) or len(e) != 2:
            error("map.edges", "expected_node_pair")
        a, b = e
        if a not in nodes or b not in nodes or nodes[b]["row"] <= nodes[a]["row"]:
            error("map.edges", "unresolved_or_nonforward_edge")
        if b in nxt[a]:
            error("map.edges", "duplicate_edge")
        nxt[a].append(b)
        edges.append([a, b])
    start = code(raw.get("current"), "map.current")
    q = raw.get("quest") or {}
    total = number(q.get("total"), "map.quest.total")
    done = number(q.get("completed"), "map.quest.completed")
    source = code(q.get("count_source"), "map.quest.count_source")
    if done is not None and total is not None and done > total:
        error("map.quest.completed", "progress_exceeds_total")
    remaining = total - done if None not in (total, done) and source in {
        "public_quest", "verified_history"
    } else None
    if not nodes or start is None or status in {"unknown", "not_applicable"}:
        if status == "complete":
            error("map.current", "missing_graph_or_current")
        return {"status": status, "source": "public_snapshot", "reason": reason,
                "current": start, "nodes": list(nodes.values()), "edges": edges,
                "quest": {"total": total, "completed": done, "remaining": remaining,
                          "count_source": source}, "reachable": "unknown"}
    if start not in nodes:
        error("map.current", "unknown_node")

    metrics = {"questions": {"QUESTION", "EVENT", "?"}, "elites": {"ELITE"},
               "campfires": {"CAMPFIRE", "REST"}, "fights": {"FIGHT", "COMBAT", "MONSTER"}}
    lo = {start: dict.fromkeys(metrics, 0)}
    hi = {start: dict.fromkeys(metrics, 0)}
    # The maximum-question path to each node suffices for threshold crossing.
    paths = {start: [start]}
    # Costs on routes up to their first camp (excluding the already visited start).
    hard = {start: [0, 0]}
    first_camp_costs = []
    uncamped_costs = []
    witness = [start] if remaining == 0 else None
    for a in sorted(nodes, key=lambda k: (nodes[k]["row"], nodes[k]["col"], k)):
        if a not in lo:
            continue
        if remaining is not None and hi[a]["questions"] >= remaining and witness is None:
            witness = paths[a]
        if a in hard and not nxt[a]:
            uncamped_costs.append(hard[a])
        for b in nxt[a]:
            kind = nodes[b]["kind"].upper()
            lower = {m: lo[a][m] + (kind in kinds) for m, kinds in metrics.items()}
            upper = {m: hi[a][m] + (kind in kinds) for m, kinds in metrics.items()}
            if b not in paths or upper["questions"] > hi[b]["questions"]:
                paths[b] = [*paths[a], b]
            if b in lo:
                lower = {m: min(lo[b][m], v) for m, v in lower.items()}
                upper = {m: max(hi[b][m], v) for m, v in upper.items()}
            lo[b], hi[b] = lower, upper
            if a in hard:
                cost = [v + (kind in {"ELITE", "FIGHT", "COMBAT", "MONSTER"})
                        for v in hard[a]]
                if kind in metrics["campfires"]:
                    first_camp_costs.append(cost)
                elif b not in hard:
                    hard[b] = cost
                else:
                    hard[b] = [min(hard[b][0], cost[0]), max(hard[b][1], cost[1])]
    leaves = [k for k in lo if not nxt[k]]
    bounds = {m: [min(lo[k][m] for k in leaves), max(hi[k][m] for k in leaves)]
              for m in metrics}

    def cost_range(values):
        return [min(v[0] for v in values), max(v[1] for v in values)] if values else None

    return {"status": status, "source": "public_snapshot",
            **({"reason": reason} if status != "complete" else {}),
            "boss": entity(raw.get("boss"), "map.boss"), "current": start,
            "nodes": list(nodes.values()), "edges": edges, "visible_path_bounds": bounds,
            "fights_to_first_camp": cost_range(first_camp_costs),
            "fights_on_paths_without_camp": cost_range(uncamped_costs),
            "quest": {"total": total, "completed": done, "remaining": remaining,
                      "count_source": source},
            "reachable": ("yes" if witness else "no" if remaining is not None and
                          status == "complete" else "unknown"),
            "witness": witness, "earliest_row": nodes[witness[-1]]["row"] if witness else None}
