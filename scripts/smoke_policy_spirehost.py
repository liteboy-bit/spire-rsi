"""Run one real SpireHost episode with a SpireNet v2.2 checkpoint.

This uses the SpireAdvisor v1.7.4 inference package (the code matching Calc5/6
v2.2 weights) plus the SpireHost driver module from SpireNet.  It validates the
end-to-end path: prepared v0.114.0 game -> patched SpireHost -> raw frame ->
matching tokenizer/model -> legal action -> host step.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SERVER_ROOT = REPO_ROOT / "vendor" / "spire-advisor-server"
SPIRENET_ROOT = REPO_ROOT / "vendor" / "spirenet"
sys.path.insert(0, str(SERVER_ROOT))

import infer  # noqa: E402
from spire.host import HostConfig, HostProcess  # noqa: E402
from spire.schema import G  # noqa: E402
from spire.vocab import Catalog, Vocab  # noqa: E402

G_TERMINAL_REASON = 49
G_POLICY_DECISIONS = 51


def newest_dist() -> Path:
    dists = sorted(
        (p.parent for p in (SPIRENET_ROOT / "host" / "dist").glob("*/SpireHost.exe")),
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
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--max-steps", type=int, default=500)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--ux-guard", action="store_true")
    args = parser.parse_args()

    dist = args.dist.resolve() if args.dist else newest_dist()
    exe = dist / "SpireHost.exe"
    vocab_path = dist / "vocab" / "vocab.json"
    catalog_path = dist / "vocab" / "catalog.json"
    game_dir = SPIRENET_ROOT / "host" / "game"
    model_dir = REPO_ROOT / "runtime" / "models" / "spirenet-v2.2"
    ckpt = model_dir / f"{args.character.upper()}-s49r4-h18-v97070-ema.pt"
    # The six release checkpoints have different stems; resolve by character prefix.
    if not ckpt.is_file():
        matches = sorted(model_dir.glob(f"{args.character.upper()}-*-ema.pt"))
        if not matches:
            raise SystemExit(f"no checkpoint for {args.character} in {model_dir}")
        ckpt = matches[0]
    vocab_dir = REPO_ROOT / "runtime" / "vocab" / "spirenet-v2.2"
    for path in (exe, vocab_path, catalog_path, ckpt, vocab_dir / "removal-ratings.json"):
        if not path.is_file():
            raise SystemExit(f"missing {path}")

    t_load0 = time.perf_counter()
    model = infer.load_model(
        ckpt,
        device=__import__("torch").device("cpu"),
        weights="ema",
        vocab_dir=vocab_dir,
    )
    engine = infer.AdvisorEngine.from_loaded_model(model, ux_guard=args.ux_guard)
    load_seconds = time.perf_counter() - t_load0
    print(
        f"model={ckpt.name} char={args.character} version={model.version} "
        f"reset_flags={model.reset_flags} expected_tables={model.expected_n_tables} "
        f"load_s={load_seconds:.1f}",
        file=sys.stderr,
    )

    vocab = Vocab.load(vocab_path)
    catalog = Catalog.load(catalog_path, vocab)
    log_path = (
        REPO_ROOT
        / "artifacts"
        / "host-smoke"
        / f"SpireHost-policy-{args.character.lower()}-{args.seed}.stderr.log"
    )
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if log_path.exists():
        log_path.unlink()

    cfg = HostConfig(
        command=(str(exe), "--serve"),
        cwd=str(SPIRENET_ROOT),
        env=host_env(game_dir),
        start_timeout=180.0,
        reset_timeout=180.0,
        step_timeout=30.0,
        verify_hashes=True,
        expected_hashes=(vocab.hash, catalog.hash),
        name="spirehost-policy",
        transport="stdio",
        log_path=str(log_path),
    )

    char_id = vocab.id("character", args.character)
    req_id = 0
    prev_action = -1
    decisions = 0
    result: int | None = None
    terminal_reason: int | None = None
    policy_decisions: int | None = None
    first_action: int | None = None
    furthest_floor = 0
    final_floor = 0
    inference_errors = 0
    t0 = time.perf_counter()
    try:
        with HostProcess(cfg) as host:
            frame = host.reset(
                args.seed,
                [char_id],
                ascension=args.ascension,
                flags=int(model.reset_flags),
            )
            final_floor = int(frame.gvals[G.TOTAL_FLOOR])
            furthest_floor = max(furthest_floor, final_floor)
            while not frame.is_terminal and decisions < args.max_steps:
                req_id += 1
                resp = engine.infer(
                    req_id=req_id,
                    game=f"smoke-{args.character}-{args.seed}",
                    frame_bytes=bytes(frame.payload),
                    prev_action=prev_action,
                    peek=False,
                )
                if not resp.get("ok"):
                    raise RuntimeError(f"inference failed: {resp}")
                actions = [
                    a for a in resp["actions"]
                    if not a.get("banned") and a.get("prob", 0.0) > 0.0
                ]
                if not actions:
                    raise RuntimeError(f"no selectable action: {resp['actions'][:3]}")
                action = int(actions[0]["row"])
                if first_action is None:
                    first_action = action
                frame = host.step(action)
                final_floor = int(frame.gvals[G.TOTAL_FLOOR])
                furthest_floor = max(furthest_floor, final_floor)
                prev_action = action
                decisions += 1
            if frame.is_terminal:
                result = int(frame.result)
                terminal_reason = int(frame.gvals[G_TERMINAL_REASON])
                policy_decisions = int(frame.gvals[G_POLICY_DECISIONS])
    except Exception as exc:  # noqa: BLE001
        inference_errors += 1
        sys.stderr.write(f"policy smoke failed: {type(exc).__name__}: {exc}\n")
        if log_path.is_file():
            tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-30:]
            sys.stderr.write("\n".join(tail) + "\n")
        return 1

    summary = {
        "ok": frame.is_terminal or decisions >= args.max_steps,
        "dist": str(dist),
        "model": ckpt.name,
        "model_version": model.version,
        "reset_flags": int(model.reset_flags),
        "expected_n_tables": int(model.expected_n_tables),
        "character": args.character,
        "character_id": char_id,
        "ascension": args.ascension,
        "seed": args.seed,
        "decisions": decisions,
        "first_action": first_action,
        "furthest_floor": furthest_floor,
        "final_floor": final_floor,
        "terminal": frame.is_terminal,
        "result": result,
        "result_name": {0: "IN_PROGRESS", 1: "WIN", 2: "LOSS", 3: "ABORTED"}.get(
            result, str(result)
        ),
        "terminal_reason": terminal_reason,
        "policy_decisions": policy_decisions,
        "load_seconds": round(load_seconds, 3),
        "wall_seconds": round(time.perf_counter() - t0, 3),
        "inference_errors": inference_errors,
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
