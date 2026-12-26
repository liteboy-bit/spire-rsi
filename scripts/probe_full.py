"""Sample each decision kind from a real SpireNet-driven episode."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

# Direct script execution needs the source tree on sys.path before these imports.
from spire_rsi.baselines.spirenet import (  # type: ignore  # noqa: E402
    SpireNetBaseline,
    _host_env,
    resolve_runtime_paths,
)
from spire_rsi.config import REPO_ROOT, load_config  # type: ignore  # noqa: E402


def main() -> None:
    cfg = load_config(REPO / "configs" / "dsh-volcano-gateway.yaml")
    paths = resolve_runtime_paths(cfg)
    baseline = SpireNetBaseline(paths, "IRONCLAD")
    engine = baseline._infer.AdvisorEngine.from_loaded_model(baseline.model, ux_guard=False)
    from spire.host import HostConfig, HostProcess  # type: ignore

    host_config = HostConfig(
        command=(str(paths.host_dist / "SpireHost.exe"), "--serve"),
        cwd=str(REPO_ROOT / "vendor" / "spirenet"),
        env=_host_env(paths.game_dir),
        start_timeout=180.0,
        reset_timeout=180.0,
        step_timeout=30.0,
        verify_hashes=True,
        expected_hashes=(baseline.vocab.hash, baseline.catalog.hash),
        name="probe-full",
        transport="stdio",
        log_path=str(REPO / "artifacts" / "probe-full.stderr.log"),
    )
    samples: dict[int, dict] = {}
    seen_actions: set[tuple[int, int]] = set()
    action_samples: list[dict] = []
    with HostProcess(host_config) as host:
        frame = host.reset(11, [baseline.character_id], ascension=10, flags=134216475)
        req_id = 0
        prev_action = -1
        while not frame.is_terminal:
            kind = int(frame.gvals[0])
            if kind not in samples:
                samples[kind] = {
                    "kind": kind,
                    "step_id": int(frame.step_id),
                    "gvals": list(frame.gvals),
                    "rows": list(frame.rows),
                    "actions": frame.tables[15].tolist(),
                    "seats": frame.tables[0].tolist(),
                    "cards": frame.tables[1].tolist(),
                    "creatures": frame.tables[3].tolist(),
                    "options": frame.tables[12].tolist(),
                    "refs": frame.tables[13].tolist(),
                    "cells": frame.tables[14].tolist(),
                }
            for row in frame.tables[15].tolist():
                key = (kind, int(row[0]))
                if key not in seen_actions:
                    seen_actions.add(key)
                    action_samples.append(
                        {
                            "kind": kind,
                            "verb": int(row[0]),
                            "action": row,
                            "gvals": list(frame.gvals),
                            "cards": frame.tables[1].tolist(),
                            "creatures": frame.tables[3].tolist(),
                            "options": frame.tables[12].tolist(),
                            "refs": frame.tables[13].tolist(),
                        }
                    )
            req_id += 1
            response = engine.infer(
                req_id=req_id,
                game="probe-full",
                frame_bytes=bytes(frame.payload),
                prev_action=prev_action,
                peek=False,
            )
            candidates = [
                a
                for a in response.get("actions", [])
                if not a.get("banned") and float(a.get("prob", 0.0)) > 0.0
            ]
            action = int(max(candidates, key=lambda a: a["prob"])["row"])
            frame = host.step(action)
            prev_action = action
    out = {
        "samples": list(samples.values()),
        "action_samples": action_samples,
        "terminal": int(frame.result),
    }
    (REPO / "artifacts" / "probe-full.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(
        "kinds", sorted(samples), "action_verbs",
        sorted({s["verb"] for s in action_samples}), "result", frame.result,
    )


if __name__ == "__main__":
    main()
