"""Launch the restricted Spire MCP stdio server for P-group runs."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from spire_rsi.p_group.mcp_server import serve_stdio  # noqa: E402
from spire_rsi.p_group.spire_session import (  # noqa: E402
    LazySpireSession,
    SpireHostSession,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        default=str(REPO_ROOT / "configs" / "dsh-volcano-gateway.yaml"),
    )
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--character", default="IRONCLAD")
    parser.add_argument("--ascension", type=int, default=10)
    parser.add_argument("--max-decisions", type=int, default=2000)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--product-label", default="dsh")
    parser.add_argument("--model-label", default="deepseek-v4.1-flash")
    parser.add_argument("--reasoning-effort", default="medium")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    def factory() -> SpireHostSession:
        return SpireHostSession(
            config_path=args.config,
            seed=args.seed,
            character=args.character,
            ascension=args.ascension,
            max_decisions=args.max_decisions,
            output_dir=args.output_dir,
            product_label=args.product_label,
            model_label=args.model_label,
            reasoning_effort=args.reasoning_effort,
        )

    session = LazySpireSession(factory)
    try:
        return serve_stdio(session)
    except Exception as exc:  # noqa: BLE001 - report startup/runtime failure on stderr
        print(f"spire-p-group MCP server failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
