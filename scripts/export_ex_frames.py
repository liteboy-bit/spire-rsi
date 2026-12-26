"""Collaborator one-command read-only EX frame/case bundle exporter for v0.114.0 SpireHost.

Runs SpireAdvisor unmodified on dedicated EX dev seeds (rejecting sealed test seeds)
and exports a capture.read_bundle()-validated directory without seeds or host paths.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from spire_rsi.baselines.spirenet import resolve_runtime_paths  # noqa: E402
from spire_rsi.config import load_config  # noqa: E402
from spire_rsi.explain.host_exporter import DEFAULT_SCENES, export_from_host  # noqa: E402


def _parse_seeds(raw: str) -> list[int]:
    seeds: list[int] = []
    for part in raw.split(","):
        token = part.strip()
        if not token:
            continue
        if ".." in token:
            lo_s, hi_s = token.split("..", 1)
            lo, hi = int(lo_s), int(hi_s)
            if hi < lo:
                raise ValueError(f"invalid seed range: {token}")
            seeds.extend(range(lo, hi + 1))
        else:
            seeds.append(int(token))
    return seeds


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only pre-step EX bundle exporter for v0.114.0 SpireHost"
    )
    parser.add_argument("--config", type=Path, default=REPO_ROOT / "configs" / "default.yaml")
    parser.add_argument("--seeds", required=True, help="e.g. '4000' or '4000..4019'")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--experiment-id", default="host_v0114_dev")
    parser.add_argument("--character", default="IRONCLAD")
    parser.add_argument("--ascension", type=int, default=10)
    parser.add_argument("--scenes", default=",".join(sorted(DEFAULT_SCENES)))
    parser.add_argument("--max-per-episode", type=int, default=8)
    parser.add_argument("--first-card-reward-only", action="store_true")
    parser.add_argument("--include-frames", action="store_true")
    parser.add_argument(
        "--allow-unverified-raw-frames",
        action="store_true",
        help="Explicitly allow exporting raw unverified host frames (marks bundle_verified=False)",
    )
    parser.add_argument("--no-ux-guard", action="store_true")
    parser.add_argument("--allow-main-dev-splits", action="store_true")
    parser.add_argument("--audit-out", type=Path, help="Optional local-only source audit JSON")
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    paths = resolve_runtime_paths(cfg)
    seeds = _parse_seeds(args.seeds)
    scenes = [s.strip().upper() for s in args.scenes.split(",") if s.strip()]

    summary = export_from_host(
        paths,
        seeds=seeds,
        output_dir=args.output_dir,
        experiment_id=args.experiment_id,
        character=args.character,
        ascension=args.ascension,
        ux_guard=not args.no_ux_guard,
        scenes=scenes,
        max_per_episode=args.max_per_episode,
        first_card_reward_only=args.first_card_reward_only,
        include_frames=args.include_frames,
        allow_unverified_raw_frames=args.allow_unverified_raw_frames,
        allow_main_dev_splits=args.allow_main_dev_splits,
    )
    if args.audit_out is not None:
        args.audit_out.parent.mkdir(parents=True, exist_ok=True)
        args.audit_out.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    # Print compact public-safe summary (no seed list).
    public_view = {k: v for k, v in summary.items() if k != "episodes"}
    print(json.dumps(public_view, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
