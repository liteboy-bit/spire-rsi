"""Backfill floor fields in existing LLM episode artifacts.

Older M1-03 runs were written before the episode/decision logs carried floor
fields.  Their action logs are still deterministic replays of the same seeded
SpireHost episode, so this tool can recover the furthest total floor without
calling the LLM again.  It only rewrites clean (non-error) summaries and verifies
that the replayed terminal result and decision count match the original.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from spire_rsi.baselines.spirenet import _host_env, resolve_runtime_paths  # noqa: E402
from spire_rsi.config import REPO_ROOT, load_config  # noqa: E402
from spire_rsi.floor_progress import FloorProgress  # noqa: E402
from spire_rsi.llm.spire_obs import PublicFrameRenderer  # noqa: E402


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )
    temporary.replace(path)


def _load_summary(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        value = json.loads(line)
        if not isinstance(value, dict):
            raise ValueError(f"{path}:{line_number}: decision row is not an object")
        rows.append(value)
    return rows


def _has_floor(record: dict[str, Any]) -> bool:
    return all(isinstance(record.get(name), int) for name in ("act", "act_floor", "total_floor"))


def _persist_from_logs(
    summary: dict[str, Any], records: list[dict[str, Any]], log_path: Path
) -> bool:
    if not records or not all(_has_floor(record) for record in records):
        return False
    progress = FloorProgress()
    for record in records:
        progress.observe(int(record["total_floor"]))
    summary.update(progress.as_summary_fields())
    _write_jsonl(log_path, records)
    return True


def _replay(
    *,
    paths: Any,
    renderer: Any,
    summary: dict[str, Any],
    records: list[dict[str, Any]],
    log_path: Path,
) -> dict[str, Any]:
    if str(paths.server_dir) not in sys.path:
        sys.path.insert(0, str(paths.server_dir))
    from spire.host import HostConfig, HostProcess  # type: ignore

    G = renderer.S.G
    character = str(summary["character"]).upper()
    character_id = int(renderer.vocab.id("character", character))
    seed = int(summary["seed"])
    log_dir = REPO_ROOT / "artifacts" / "llm-eval"
    log_dir.mkdir(parents=True, exist_ok=True)
    host_log = log_dir / f"floor-replay-{character.lower()}-{seed}.stderr.log"
    host_config = HostConfig(
        command=(str(paths.host_dist / "SpireHost.exe"), "--serve"),
        cwd=str(REPO_ROOT / "vendor" / "spirenet"),
        env=_host_env(paths.game_dir),
        start_timeout=180.0,
        reset_timeout=180.0,
        step_timeout=30.0,
        verify_hashes=True,
        expected_hashes=(renderer.vocab.hash, renderer.catalog.hash),
        name=f"floor-replay-{character.lower()}-{seed}",
        transport="stdio",
        log_path=str(host_log),
    )

    progress = FloorProgress()
    annotated = [dict(record) for record in records]
    with HostProcess(host_config) as host:
        frame = host.reset(
            seed,
            [character_id],
            ascension=int(summary["ascension"]),
            flags=int(summary["reset_flags"]),
        )
        progress.observe(int(frame.gvals[G.TOTAL_FLOOR]))
        for index, record in enumerate(annotated):
            kind = int(frame.gvals[G.KIND])
            if kind != int(record["kind"]):
                raise RuntimeError(
                    f"seed {seed} decision {index + 1}: replayed kind {kind} "
                    f"!= logged kind {record['kind']}"
                )
            step_id = int(record.get("step_id", -1))
            if step_id >= 0 and step_id != int(frame.step_id):
                raise RuntimeError(
                    f"seed {seed} decision {index + 1}: replayed step_id "
                    f"{int(frame.step_id)} != logged {step_id}"
                )
            record["act"] = int(frame.gvals[G.ACT_INDEX]) + 1
            record["act_floor"] = int(frame.gvals[G.ACT_FLOOR])
            record["total_floor"] = int(frame.gvals[G.TOTAL_FLOOR])
            frame = host.step(int(record["action"]))
            progress.observe(int(frame.gvals[G.TOTAL_FLOOR]))

    expected_decisions = int(summary.get("decisions", -1))
    if len(annotated) != expected_decisions:
        raise RuntimeError(
            f"seed {seed}: replayed {len(annotated)} decisions "
            f"but summary says {expected_decisions}"
        )
    expected_result = summary.get("result")
    if expected_result is not None:
        if not frame.is_terminal or int(frame.result) != int(expected_result):
            raise RuntimeError(
                f"seed {seed}: replayed terminal result "
                f"{int(frame.result) if frame.is_terminal else 'INCOMPLETE'} "
                f"!= summary result {expected_result}"
            )

    summary.update(progress.as_summary_fields())
    _write_jsonl(log_path, annotated)
    return summary


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        default=str(REPO_ROOT / "configs" / "dsh-volcano-gateway.yaml"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / "artifacts" / "llm-eval" / "m1-03-meta-val-json",
    )
    parser.add_argument("--seed", type=int, action="append", dest="seeds")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    output_dir = args.output_dir.expanduser().resolve()
    if not output_dir.is_dir():
        raise SystemExit(f"output directory not found: {output_dir}")
    config = load_config(args.config)
    paths = resolve_runtime_paths(config)
    renderer = PublicFrameRenderer(paths)

    summaries = sorted(output_dir.glob("seed-*.json"))
    if args.seeds:
        wanted = set(args.seeds)
        summaries = [
            path
            for path in summaries
            if path.stem.removeprefix("seed-").isdigit()
            and int(path.stem.removeprefix("seed-")) in wanted
        ]
    if args.limit is not None:
        summaries = summaries[: args.limit]

    changed = 0
    skipped = 0
    for summary_path in summaries:
        summary = _load_summary(summary_path)
        if summary is None:
            print(f"{summary_path.name}: unreadable, skipped")
            skipped += 1
            continue
        if summary.get("error"):
            print(f"{summary_path.name}: error summary, skipped")
            skipped += 1
            continue

        seed = int(summary.get("seed", 0))
        default_log = output_dir / f"seed-{seed}.jsonl"
        log_value = summary.get("decision_log")
        log_path = Path(log_value) if log_value else default_log
        if not log_path.is_file():
            print(f"{summary_path.name}: decision log missing at {log_path}, skipped")
            skipped += 1
            continue
        records = _load_jsonl(log_path)

        has_summary_floor = all(
            isinstance(summary.get(name), int)
            for name in ("furthest_floor", "final_floor")
        )
        has_log_floor = bool(records) and all(_has_floor(row) for row in records)
        if has_summary_floor and has_log_floor:
            print(f"{summary_path.name}: already has floor fields, skipped")
            skipped += 1
            continue

        if args.dry_run:
            print(
                f"{summary_path.name}: would backfill "
                f"(summary_floor={has_summary_floor}, log_floor={has_log_floor})"
            )
            changed += 1
            continue

        started = time.perf_counter()
        try:
            if not _persist_from_logs(summary, records, log_path):
                _replay(
                    paths=paths,
                    renderer=renderer,
                    summary=summary,
                    records=records,
                    log_path=log_path,
                )
            _write_json(summary_path, summary)
        except Exception as exc:  # noqa: BLE001 - continue with other seeds
            print(f"{summary_path.name}: FAILED ({type(exc).__name__}: {exc})")
            skipped += 1
            continue
        changed += 1
        print(
            f"{summary_path.name}: backfilled furthest_floor={summary['furthest_floor']} "
            f"final_floor={summary['final_floor']} in {time.perf_counter() - started:.1f}s"
        )

    print(f"changed={changed} skipped={skipped} total={len(summaries)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
