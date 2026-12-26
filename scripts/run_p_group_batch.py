"""Run a resumable batch of paired P-group DSH seeds."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path

TERMINAL_RESULTS = {"WIN", "LOSS"}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _read_summary(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _is_terminal(summary: dict | None) -> bool:
    return bool(
        summary
        and not summary.get("error")
        and summary.get("result_name") in TERMINAL_RESULTS
        and summary.get("completed")
    )


def _archive_incomplete(run_dir: Path, failed_root: Path, seed: int) -> Path | None:
    if not run_dir.exists():
        return None
    failed_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    destination = failed_root / f"seed-{seed}-{stamp}"
    suffix = 1
    while destination.exists():
        destination = failed_root / f"seed-{seed}-{stamp}-{suffix}"
        suffix += 1
    shutil.move(str(run_dir), str(destination))
    return destination


def run_seed(
    *,
    seed: int,
    output_root: Path,
    runner: Path,
    repo_root: Path,
    powershell: str,
    dsh: str,
    character: str,
    ascension: int,
    max_decisions: int,
    retries: int,
    timeout: int,
) -> dict:
    run_dir = output_root / f"seed-{seed}"
    summary_path = run_dir / "summary.json"
    started = time.perf_counter()
    attempts: list[dict] = []
    failed_root = output_root / "_failed"

    for attempt in range(1, retries + 2):
        existing = _read_summary(summary_path)
        if _is_terminal(existing):
            return {
                "seed": seed,
                "status": "already_complete",
                "attempts": attempts,
                "duration_seconds": round(time.perf_counter() - started, 3),
                "summary": str(summary_path),
            }
        archived = None
        if run_dir.exists():
            archived = _archive_incomplete(run_dir, failed_root, seed)
        command = [
            powershell,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(runner),
            "-Seed",
            str(seed),
            "-Character",
            character,
            "-Ascension",
            str(ascension),
            "-MaxDecisions",
            str(max_decisions),
            "-OutputDir",
            str(run_dir),
            "-Dsh",
            dsh,
        ]
        started_attempt = time.perf_counter()
        error: str | None = None
        exit_code: int | None = None
        stdout = ""
        stderr = ""
        try:
            completed = subprocess.run(
                command,
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
            exit_code = completed.returncode
            stdout = completed.stdout
            stderr = completed.stderr
        except subprocess.TimeoutExpired as exc:
            error = f"timeout after {timeout}s"
            stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
            stderr = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
        except OSError as exc:
            error = f"{type(exc).__name__}: {exc}"
        duration = round(time.perf_counter() - started_attempt, 3)
        output_dir = run_dir if run_dir.exists() else (archived or run_dir)
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
            (output_dir / "runner.out").write_text(stdout, encoding="utf-8")
            (output_dir / "runner.err").write_text(stderr, encoding="utf-8")
        except OSError:
            pass
        summary = _read_summary(summary_path)
        success = exit_code == 0 and _is_terminal(summary)
        attempts.append(
            {
                "attempt": attempt,
                "exit_code": exit_code,
                "error": error,
                "duration_seconds": duration,
                "archived_previous": str(archived) if archived else None,
                "terminal": _is_terminal(summary),
                "result_name": summary.get("result_name") if summary else None,
            }
        )
        if success:
            return {
                "seed": seed,
                "status": "complete",
                "attempts": attempts,
                "duration_seconds": round(time.perf_counter() - started, 3),
                "summary": str(summary_path),
            }
        if error is None:
            error = f"exit {exit_code}, terminal={bool(summary and summary.get('completed'))}"
        if attempt > retries:
            break
    return {
        "seed": seed,
        "status": "failed",
        "attempts": attempts,
        "duration_seconds": round(time.perf_counter() - started, 3),
        "summary": str(summary_path),
        "error": error,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed-start", type=int, required=True)
    parser.add_argument("--seed-end", type=int, required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--output-root", required=True)
    parser.add_argument("--dsh", default=r"C:\Users\zouwei\bin\dsh.cmd")
    parser.add_argument("--runner", default=None, help="override the PowerShell runner path")
    parser.add_argument("--powershell", default="powershell")
    parser.add_argument("--character", default="IRONCLAD")
    parser.add_argument("--ascension", type=int, default=10)
    parser.add_argument("--max-decisions", type=int, default=2000)
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=14400)
    args = parser.parse_args()

    if args.seed_end < args.seed_start:
        raise SystemExit("seed-end must be >= seed-start")
    if args.workers < 1:
        raise SystemExit("workers must be positive")
    if args.retries < 0:
        raise SystemExit("retries must be >= 0")

    repo_root = Path(__file__).resolve().parents[1]
    runner = Path(args.runner) if args.runner else repo_root / "scripts" / "run_p_group_dsh.ps1"
    if not runner.is_absolute():
        runner = (repo_root / runner).resolve()
    output_root = Path(args.output_root)
    if not output_root.is_absolute():
        output_root = (repo_root / output_root).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    started_at = _now()
    seeds = list(range(args.seed_start, args.seed_end + 1))
    results: list[dict] = []
    lock = threading.Lock()

    def task(seed: int) -> dict:
        result = run_seed(
            seed=seed,
            output_root=output_root,
            runner=runner,
            repo_root=repo_root,
            powershell=args.powershell,
            dsh=args.dsh,
            character=args.character,
            ascension=args.ascension,
            max_decisions=args.max_decisions,
            retries=args.retries,
            timeout=args.timeout,
        )
        with lock:
            results.append(result)
            print(
                f"seed {seed}: {result['status']} "
                f"duration={result['duration_seconds']}s",
                flush=True,
            )
        return result

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(task, seed): seed for seed in seeds}
        for future in as_completed(futures):
            future.result()

    results.sort(key=lambda row: int(row["seed"]))
    failed = [row for row in results if row["status"] == "failed"]
    batch = {
        "schema_version": "spire-p-group-batch-v1",
        "started_at": started_at,
        "finished_at": _now(),
        "seed_start": args.seed_start,
        "seed_end": args.seed_end,
        "workers": args.workers,
        "retries": args.retries,
        "n_requested": len(seeds),
        "n_complete": sum(
            1
            for row in results
            if row["status"] in {"complete", "already_complete"}
        ),
        "n_failed": len(failed),
        "results": results,
    }
    (output_root / "batch.json").write_text(
        json.dumps(batch, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"batch complete: {batch['n_complete']}/{batch['n_requested']} "
        f"failed={batch['n_failed']}",
        flush=True,
    )
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
