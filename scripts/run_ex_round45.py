"""Round 4.5 CLI: preflight -> real --approved-digest SHA256 -> score."""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from spire_rsi.explain.commands import round45

    raise SystemExit(round45())
