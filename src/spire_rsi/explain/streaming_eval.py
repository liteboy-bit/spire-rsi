"""R4 frozen paired wires, DeepSeek streaming and all-attempt metrics."""

import math
import re
import time
from collections import Counter

import httpx

from . import blind_benchmark as bench
from .general_knowledge import block
from .records import digest, loads

MODEL = "deepseek-flash"
BASE = "https://api.deepseek.com/v1"
PROXY = "http://127.0.0.1:7890"
LIMIT = 120_000
ARMS = {
    "R4-A": ("low", "EX0"),
    "R4-B": ("low", "EX2"),
    "R4-C": ("high", "EX0"),
    "R4-D": ("high", "EX2"),
}
SIDEBAR = (
    "你在铁甲A10玩家的实时侧栏做快评。仅依据当前公开信息，用简体中文紧凑Markdown，"
    "全文130至180字。直接从具体动作和原因写起，不要标题、固定开场、占位符或短ID。"
    "比较最强替代项，说明何时改选，给出下一步和用药条件。缺信息须标明，勿编数值。"
)


def arms(task, index):
    keys = list(ARMS) if task == "B3" else ["EX0", "EX2"]
    offset = index % len(keys)
    return keys[offset:] + keys[:offset]


def payload(arm, base, extra):
    effort, mode = ARMS.get(arm, ("high", arm))
    body = {
        "model": MODEL,
        "reasoning_effort": effort,
        "messages": [
            {"role": "system", "content": SIDEBAR if arm in ARMS else bench.BLIND},
            {"role": "user", "content": base},
        ],
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": 2304,
    }
    if mode == "EX2":
        body["messages"].append({"role": "user", "content": extra.strip()})
    if arm not in ARMS:
        body["response_format"] = {"type": "json_object"}
    return body


def check_pair(jobs):
    first = jobs[0]
    task, index = first["task"], first["index"]
    if [x["arm"] for x in jobs] != arms(task, index):
        raise ValueError("unbalanced_arms")
    base = first["body"]["messages"][1]["content"]
    extra = next(
        (j["body"]["messages"][2]["content"] for j in jobs if len(j["body"]["messages"]) == 3), ""
    )
    if not extra or len(extra.encode()) > 800:
        raise ValueError("invalid_knowledge_block")
    for j in jobs:
        if (j["task"], j["index"], j["screen"]) != (task, index, first["screen"]):
            raise ValueError("mixed_pair")
        if (
            bench.compact(j["body"]) != bench.compact(payload(j["arm"], base, extra))
            or bench.audit(j["body"]) != j["hash"]
        ):
            raise ValueError("wire_changed")


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8") as f:
        f.write(bench.compact(obj) + "\n")


def preflight(data, artifacts, out):
    catalog = bench.read(data / "knowledge/sts2_v01150_zh.json")
    if catalog["meta"]["game"] != "v0.115.0":
        raise ValueError("wrong_reference_version")
    pool, excluded = bench.pool(data, artifacts)
    items = bench.sample(pool)
    jobs, questions, private, report = [], {}, [], []
    counts = Counter()
    for x, (q, mapping, base, recall) in zip(items, bench.prepare(items, catalog), strict=True):
        task = x["task"]
        index = counts[task]
        counts[task] += 1
        screen = f"{task}-{index + 1:02}"
        questions[screen] = q
        private.append(dict(x, screen=screen, mapping=mapping, recall=recall))
        pair = []
        for arm in arms(task, index):
            body = payload(arm, base, block(recall["entries"]))
            pin = bench.audit(body, (*bench.RUNS, *mapping["all_keys"], mapping["case_id"]))
            pair.append(
                {
                    "task": task,
                    "index": index,
                    "screen": screen,
                    "arm": arm,
                    "body": body,
                    "hash": pin,
                }
            )
        check_pair(pair)
        jobs.extend(pair)
        report.append(
            {
                "screen": screen,
                "n": len(q["actions"]),
                "scene": q["scene"],
                "stratum": x["stratum"],
                "base_hash": digest(base),
                "upper_tokens": recall["upper_tokens"],
                "entries": len(recall["entries"]),
            }
        )
    if counts != {"B1": 12, "B3": 6, "reserve": 8}:
        raise ValueError("wrong_sample")
    plan = {"jobs": sorted(jobs, key=lambda j: j["task"]), "questions": questions}
    validate_plan(plan, digest(plan))
    summary = {
        "pool": len(pool),
        "dev_runs_excluded": len(excluded),
        "counts": dict(counts),
        "wires": len(jobs),
        "paid_calls": 0,
        "audit": "pass",
        "plan_digest": digest(plan),
        "private_digest": digest(private),
        "screens": report,
    }
    save(out / "restricted/scorer.json", private)
    save(out / "public/plan.json", plan)
    save(out / "manifest.json", summary)
    return {k: v for k, v in summary.items() if k != "screens"}


def visible(text):
    """Eight substantive characters beyond headings and canned introductions."""
    text = re.sub(r"(?m)^#+[^\n]*(?:\n|$)", "", text)
    text = re.sub(r"[*_\x60#>\s…。，！：:.-]", "", text)
    text = re.sub(r"^(?:思考中|正在分析|分析中|请稍候|好的|建议|推荐|结论|首选|快评)+", "", text)
    return len(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", text)) >= 8


def attempt(client, body, clock=time.perf_counter):
    """Capture public text only, even on partial streams. Never log HTTP exceptions."""
    start = clock()
    row = {
        "text": "",
        "ttft": None,
        "finish": None,
        "model": None,
        "usage": None,
        "fatal": None,
        "status": "incomplete",
        "effort_requested": body["reasoning_effort"],
        "effort_echo": None,
        "http_status": None,
    }
    done = False
    try:
        with client.stream(
            "POST", BASE + "/chat/completions", content=bench.compact(body).encode()
        ) as response:
            row["http_status"] = response.status_code
            if response.status_code != 200:
                row["fatal"] = "auth" if response.status_code in (401, 403) else "http_no_usage"
            else:
                for line in response.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        done = True
                        break
                    chunk = loads(data)
                    if chunk.get("usage"):
                        u = chunk["usage"]
                        row["usage"] = {
                            k: u.get(k)
                            for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                        }
                        row["usage"]["reasoning_tokens"] = (
                            u.get("completion_tokens_details") or {}
                        ).get("reasoning_tokens")
                    if chunk.get("model"):
                        if chunk["model"] != MODEL:
                            row["fatal"] = "unplanned_model"
                            break
                        row["model"] = MODEL
                    if chunk.get("reasoning_effort"):
                        if chunk["reasoning_effort"] != body["reasoning_effort"]:
                            row["fatal"] = "effort_mismatch"
                            break
                        row["effort_echo"] = chunk["reasoning_effort"]
                    for choice in chunk.get("choices", []):
                        row["text"] += choice.get("delta", {}).get("content") or ""
                        if row["ttft"] is None and visible(row["text"]):
                            row["ttft"] = clock() - start
                        if choice.get("finish_reason"):
                            row["finish"] = choice["finish_reason"]
    except (httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError):
        row["status"] = "stream_error"
    row["seconds"] = clock() - start
    u = row["usage"]
    if (
        not u
        or any(
            type(u[k]) is not int or u[k] < 0
            for k in ("prompt_tokens", "completion_tokens", "total_tokens")
        )
        or not u["prompt_tokens"]
        or u["total_tokens"] != (u["prompt_tokens"] + u["completion_tokens"])
    ):
        row["fatal"] = row["fatal"] or "missing_or_invalid_usage"
    if not row["model"]:
        row["fatal"] = row["fatal"] or "missing_model"
    if row["fatal"]:
        row["status"] = "halt"
    elif row["finish"] == "length":
        row["status"] = "truncated"
    elif done and row["finish"] == "stop" and row["text"].strip():
        row["status"] = "ok"
    return row


def reserve(body, used, calls):
    bound = len(bench.compact(body).encode()) + 512 + body["max_tokens"]
    if calls >= 24 or used + bound > LIMIT:
        raise ValueError("budget_stop")
    return bound


def validate_plan(plan, pin):
    if digest(plan) != pin:
        raise ValueError("wrong_plan")
    jobs = plan["jobs"]
    for task, count, width in (("B1", 12, 2), ("B3", 6, 4), ("reserve", 8, 2)):
        subset = [x for x in jobs if x["task"] == task]
        if len(subset) != count * width:
            raise ValueError("invalid_count")
        for i in range(count):
            pair = subset[i * width : (i + 1) * width]
            check_pair(pair)
            if pair[0]["screen"] != f"{task}-{i + 1:02}" or pair[0]["index"] != i:
                raise ValueError("wrong_screen")
    if len(jobs) != 64:
        raise ValueError("unplanned_jobs")
    return [j for j in jobs if j["task"] in ("B1", "B3")]


def execute(plan, pin, out, client):
    jobs = validate_plan(plan, pin)
    out.mkdir(parents=True, exist_ok=False)
    save(out / "dispatch.json", {"pin": pin, "jobs": [x["hash"] for x in jobs]})
    calls, used = Counter(), Counter()
    with (out / "ledger.jsonl").open("x", encoding="utf8") as log:
        for n, job in enumerate(jobs, 1):
            task, screen, arm = (job[k] for k in ("task", "screen", "arm"))
            bound = reserve(job["body"], used[task], calls[task])
            if bench.audit(job["body"]) != job["hash"]:
                raise ValueError("last_mile_change")
            calls[task] += 1
            row = attempt(client, job["body"])
            row.update(
                task=task,
                screen=screen,
                arm=arm,
                attempt=1,
                request=n,
                kind="initial",
                wire_hash=job["hash"],
                reserved=bound,
            )
            total = (row["usage"] or {}).get("total_tokens")
            if type(total) is int:
                used[task] += total
                if used[task] > LIMIT or total > bound:
                    row["fatal"] = "budget_exceeded"
            log.write(bench.compact(row) + "\n")
            log.flush()
            print(n, screen, arm, row["status"], total, round(row["seconds"], 2), flush=True)
            if task == "B1":
                path = out / f"{screen}-{arm}.json"
                receipt = bench.seal(
                    plan["questions"][screen], row["text"] if row["status"] == "ok" else "", path
                )
                save(path.with_suffix(".pin"), receipt["prediction_digest"])
            if row["fatal"]:
                raise ValueError(row["fatal"])
    return dict(used)


def timings(rows):
    def percentile(values, p):
        return sorted(values)[math.ceil(len(values) * p) - 1] if values else None

    first = [r["ttft"] for r in rows if r["ttft"] is not None]
    all_time = [r["seconds"] for r in rows]
    return {
        "attempts": len(rows),
        "status": dict(Counter(r["status"] for r in rows)),
        "visible_n": len(first),
        "wall": sum(all_time),
        "ttft_p50": percentile(first, 0.5),
        "ttft_p95": percentile(first, 0.95),
        "full_p50": percentile(all_time, 0.5),
        "full_p95": percentile(all_time, 0.95),
        "within_3s": sum(v <= 3 for v in first) / len(rows) if rows else None,
        "tokens": sum(r["usage"]["total_tokens"] for r in rows)
        if all(r["usage"] for r in rows)
        else None,
    }


def sidebar_timings(rows):
    """Keep raw timestamps; JSON wrappers are not visible Markdown recommendations."""
    reviewed = []
    for row in rows:
        text = row["text"].lstrip()
        if text.startswith(("{", "```json")):
            reviewed.append({**row, "ttft": None, "status": "wrong_format"})
        else:
            reviewed.append(row)
    result = timings(reviewed)
    complete = [r for r in reviewed if r["status"] == "ok" and r["ttft"] is not None]
    result["completed_markdown"] = timings(complete)
    return result


def evaluate(pre, real):
    """Separate scorer invocation, after paid dispatch and receipt sealing."""
    manifest = bench.read(pre / "manifest.json")
    private = bench.read(pre / "restricted/scorer.json")
    if (
        digest(private) != manifest["private_digest"]
        or bench.read(real / "dispatch.json")["pin"] != manifest["plan_digest"]
    ):
        raise ValueError("wrong_experiment")
    jobs = validate_plan(bench.read(pre / "public/plan.json"), manifest["plan_digest"])
    by_screen = {x["screen"]: x for x in private}
    rows = [loads(line) for line in (real / "ledger.jsonl").read_bytes().splitlines()]
    scores = {"EX0": [], "EX2": []}
    for row, job in zip(rows, jobs, strict=True):
        screen, arm = row["screen"], row["arm"]
        if (screen, arm, row["wire_hash"]) != (job["screen"], job["arm"], job["hash"]):
            raise ValueError("mismatched_receipt")
        if job["task"] == "B1":
            path = real / f"{screen}-{arm}.json"
            scores[arm].append(
                bench.score(
                    bench.read(path), by_screen[screen], bench.read(path.with_suffix(".pin"))
                )
            )
    data = {
        "blind": {a: bench.summary(rs) for a, rs in scores.items()},
        "scores": scores,
        "timing": {a: timings([r for r in rows if r["arm"] == a]) for a in (*scores, *ARMS)},
    }
    path = real / "metrics.json"
    if not path.exists():
        save(path, data)
    elif bench.read(path) != data:
        raise ValueError("raw_metrics_changed")
    reviewed = {a: sidebar_timings([r for r in rows if r["arm"] == a]) for a in ARMS}
    path = real / "reviewed-timing.json"
    if not path.exists():
        save(path, reviewed)
    elif bench.read(path) != reviewed:
        raise ValueError("review_changed")
    return {**data["timing"], **reviewed}
