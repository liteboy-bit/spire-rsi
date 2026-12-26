"""Dump a few headless SpireHost frames for observation/action decoding."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "vendor" / "spire-advisor-server"))

# These imports intentionally resolve the vendored server after sys.path setup.
from spire.host import HostConfig, HostProcess  # type: ignore  # noqa: E402

from spire_rsi.baselines.spirenet import _host_env  # type: ignore  # noqa: E402


def main() -> None:
    flags = 134216475
    char_id = 5  # IRONCLAD
    dist = REPO / "vendor" / "spirenet" / "host" / "dist" / "20261226-145511-rsi-v22-calc6b"
    cfg = HostConfig(
        command=(str(dist / "SpireHost.exe"), "--serve"),
        cwd=str(REPO / "vendor" / "spirenet"),
        env=_host_env(REPO / "vendor" / "spirenet" / "host" / "game"),
        start_timeout=180.0,
        reset_timeout=180.0,
        step_timeout=30.0,
        verify_hashes=False,
        name="probe",
        transport="stdio",
        log_path=str(REPO / "artifacts" / "probe-frames.stderr.log"),
    )
    out = []
    with HostProcess(cfg) as host:
        frame = host.reset(11, [char_id], ascension=10, flags=flags)
        for step in range(12):
            if frame.is_terminal:
                break
            item = {
                "step": step,
                "step_id": int(frame.step_id),
                "n_actions": int(frame.n_actions),
                "actions": frame.tables[15].tolist(),
                "seats": frame.tables[0].tolist(),
                "cards": frame.tables[1].tolist(),
                "creatures": frame.tables[3].tolist(),
                "intents": frame.tables[5].tolist(),
                "options": frame.tables[12].tolist(),
                "refs": frame.tables[13].tolist(),
                "map_nodes": frame.tables[10].tolist(),
                "glob": list(frame.gvals[:70]),
            }
            out.append(item)
            print(json.dumps(item, ensure_ascii=False))
            frame = host.step(0)
        print("TERMINAL", frame.is_terminal, frame.result)
    (REPO / "artifacts" / "probe-frames.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
