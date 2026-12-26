"""Import local STS2 v0.115.0 live frames and verify CPU replay/counterfactuals.

Run with the installed SpireAdvisor venv Python (which has PyTorch + NumPy):

    & "$env:USERPROFILE\\.spireadvisor\\venv\\Scripts\\python.exe" -B ^
        scripts\\import_live_v0115.py --experiment-id live_v0115_run1 --run-probes
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from spire_rsi.explain.live_v0115_import import (  # noqa: E402
    DEFAULT_INSTALL_DIR,
    DEFAULT_LIVE_FRAMES_DIR,
    DEFAULT_LLMADVISOR_ROOT,
    DEFAULT_MODELS_DIR,
    WEIGHTS_BY_ROLE,
    discover_live_captures,
    export_live_v0115_bundle,
    load_local_v0115_scorer,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-frames-dir", type=Path, default=DEFAULT_LIVE_FRAMES_DIR)
    parser.add_argument("--install-dir", type=Path, default=DEFAULT_INSTALL_DIR)
    parser.add_argument("--models-dir", type=Path, default=DEFAULT_MODELS_DIR)
    parser.add_argument("--llmadvisor-root", type=Path, default=DEFAULT_LLMADVISOR_ROOT)
    parser.add_argument("--role", default="IRONCLAD", choices=sorted(WEIGHTS_BY_ROLE))
    parser.add_argument("--ascension", type=int, default=10)
    parser.add_argument("--run-id", default=None, help="Filter to a single run_id directory")
    parser.add_argument(
        "--scenes",
        nargs="+",
        default=None,
        help="Filter scenes (default: CARD_REWARD EVENT REST SHOP MAP)",
    )
    parser.add_argument("--experiment-id", default="live_v0115_pilot")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Destination under artifacts/explain/ (defaults to artifacts/explain/<experiment-id>)",
    )
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--run-probes", action="store_true")
    parser.add_argument(
        "--no-verify-pins",
        action="store_true",
        help="Skip SHA-256 pin checks if running against a newer unreleased mod/weight",
    )
    args = parser.parse_args()

    out_dir = args.output_dir or (_REPO / "artifacts" / "explain" / args.experiment_id)
    captures = discover_live_captures(
        args.live_frames_dir,
        role=args.role,
        ascension=args.ascension,
        scenes=args.scenes,
        run_id=args.run_id,
    )
    if not captures:
        print(
            json.dumps(
                {
                    "status": "no_captures",
                    "live_frames_dir": str(args.live_frames_dir),
                    "role": args.role,
                    "ascension": args.ascension,
                    "hint": "Play a live run via LLMAdvisor Start-Play.ps1 first.",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2

    scorer = load_local_v0115_scorer(
        role=args.role,
        install_dir=args.install_dir,
        models_dir=args.models_dir,
        threads=args.threads,
        verify_pins=not args.no_verify_pins,
    )
    result = export_live_v0115_bundle(
        captures=captures,
        output_dir=out_dir,
        experiment_id=args.experiment_id,
        scorer=scorer,
        run_probes=args.run_probes,
        llmadvisor_root=args.llmadvisor_root,
    )
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
