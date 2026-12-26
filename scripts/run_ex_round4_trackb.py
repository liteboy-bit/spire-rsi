"""Use preflight, then real --approved-digest SHA256, then score in a fresh process."""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from spire_rsi.explain.commands import round4_trackb

    raise SystemExit(round4_trackb())
