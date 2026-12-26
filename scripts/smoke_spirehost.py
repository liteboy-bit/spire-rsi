"""Smoke-test the locally built SpireHost against the exact v0.114.0 game directory.

Runs one real Standard episode with uniformly random legal actions and checks the
frame hashes against the SpireNet v2.2 vocabulary / catalog shipped in the dist.

Usage:
    python scripts/smoke_spirehost.py
    python scripts/smoke_spirehost.py --character SILENT --ascension 10 --seed 7 --max-steps 400

The default picks the newest ``vendor/spirenet/host/dist/*/SpireHost.exe``.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
VENDOR_ROOT = REPO_ROOT / "vendor" / "spirenet"
sys.path.insert(0, str(VENDOR_ROOT / "py"))

from spire.host import HostConfig, HostProcess  # noqa: E402
from spire.schema import G  # noqa: E402
from spire.vocab import Catalog, Vocab  # noqa: E402

G_TERMINAL_REASON = 49
G_POLICY_DECISIONS = 51


def newest_dist() -> Path:
    dists = sorted(
        (p.parent for p in (VENDOR_ROOT / "host" / "dist").glob("*/SpireHost.exe")),
        key=lambda p: p.name,
    )
    if not dists:
        raise SystemExit("no SpireHost dist found; run host/make-dist.ps1 first")
    return dists[-1]


def host_env(game_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["SPIREHOST_GAME_DIR"] = str(game_dir)
    dotnet_root = os.environ.get("DOTNET_ROOT")
    if not dotnet_root:
        local = REPO_ROOT.parent / "tools" / "dotnet"
        if local.is_dir():
            dotnet_root = str(local)
    if dotnet_root:
        env["DOTNET_ROOT"] = dotnet_root
        env["PATH"] = dotnet_root + os.pathsep + env.get("PATH", "")
    return env


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", type=Path, default=None)
    parser.add_argument("--character", default="IRONCLAD")
    parser.add_argument("--ascension", type=int, default=10)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--max-steps", type=int, default=500)
    parser.add_argument("--random-seed", type=int, default=0)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    dist = args.dist.resolve() if args.dist else newest_dist()
    exe = dist / "SpireHost.exe"
    vocab_path = dist / "vocab" / "vocab.json"
    catalog_path = dist / "vocab" / "catalog.json"
    game_dir = VENDOR_ROOT / "host" / "game"
    for path in (exe, vocab_path, catalog_path):
        if not path.is_file():
            raise SystemExit(f"missing {path}")
    if not game_dir.is_dir():
        raise SystemExit(f"missing prepared game directory {game_dir}")

    vocab = Vocab.load(vocab_path)
    catalog = Catalog.load(catalog_path, vocab)
    expected_hashes = (vocab.hash, catalog.hash)
    log_path = REPO_ROOT / "artifacts" / "host-smoke" / "SpireHost.stderr.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if log_path.exists():
        log_path.unlink()

    cfg = HostConfig(
        command=(str(exe), "--serve"),
        cwd=str(VENDOR_ROOT),
        env=host_env(game_dir),
        start_timeout=180.0,
        reset_timeout=180.0,
        step_timeout=30.0,
        verify_hashes=True,
        expected_hashes=expected_hashes,
        name="spirehost-smoke",
        transport="stdio",
        log_path=str(log_path),
    )

    rng = random.Random(args.random_seed)
    t0 = time.perf_counter()
    decisions = 0
    result = None
    terminal_reason = None
    policy_decisions = None
    furthest_floor = 0
    final_floor = 0
    try:
        with HostProcess(cfg) as host:
            char_id = vocab.id("character", args.character)
            frame = host.reset(args.seed, [char_id], ascension=args.ascension)
            final_floor = int(frame.gvals[G.TOTAL_FLOOR])
            furthest_floor = max(furthest_floor, final_floor)
            while not frame.is_terminal and decisions < args.max_steps:
                frame = host.step(rng.randrange(frame.n_actions))
                final_floor = int(frame.gvals[G.TOTAL_FLOOR])
                furthest_floor = max(furthest_floor, final_floor)
                decisions += 1
            result = {0: "IN_PROGRESS", 1: "WIN", 2: "LOSS", 3: "ABORTED"}.get(
                int(frame.result), str(frame.result)
            )
            if frame.is_terminal:
                terminal_reason = frame.gvals[G_TERMINAL_REASON]
                policy_decisions = frame.gvals[G_POLICY_DECISIONS]
    except Exception as exc:  # noqa: BLE001 - smoke harness reports the failure
        sys.stderr.write(f"smoke failed: {type(exc).__name__}: {exc}\n")
        if log_path.is_file():
            tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-20:]
            sys.stderr.write("\n".join(tail) + "\n")
        return 1

    summary = {
        "ok": frame.is_terminal or decisions >= args.max_steps,
        "dist": str(dist),
        "exe": str(exe),
        "vocab_hash": hex(vocab.hash & 0xFFFFFFFF),
        "catalog_hash": hex(catalog.hash & 0xFFFFFFFF),
        "character": args.character,
        "character_id": char_id,
        "ascension": args.ascension,
        "seed": args.seed,
        "decisions": decisions,
        "furthest_floor": furthest_floor,
        "final_floor": final_floor,
        "terminal": frame.is_terminal,
        "result": result,
        "terminal_reason": terminal_reason,
        "policy_decisions": policy_decisions,
        "wall_seconds": round(time.perf_counter() - t0, 3),
        "log": str(log_path),
    }
    text = json.dumps(summary, ensure_ascii=False, indent=2)
    print(text)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
