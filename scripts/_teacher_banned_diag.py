"""Diagnose teacher probability mass on banned actions for one meta-train seed."""

from __future__ import annotations

from pathlib import Path
import sys

from spire_rsi.baselines.spirenet import (
    SpireNetBaseline,
    _host_env,
    resolve_runtime_paths,
)
from spire_rsi.config import load_config
from spire_rsi.llm.spire_obs import KIND_NAMES, PublicFrameRenderer


def main() -> int:
    paths = resolve_runtime_paths(load_config())
    if str(paths.server_dir) not in sys.path:
        sys.path.insert(0, str(paths.server_dir))
    from spire.schema import G  # type: ignore

    renderer = PublicFrameRenderer(paths)
    baseline = SpireNetBaseline(paths, "IRONCLAD")
    engine = baseline.create_engine()
    host_config = baseline._host_config_cls(
        command=(str(paths.host_dist / "SpireHost.exe"), "--serve"),
        cwd=str(Path.cwd() / "vendor" / "spirenet"),
        env=_host_env(paths.game_dir),
        start_timeout=180.0,
        reset_timeout=180.0,
        step_timeout=30.0,
        verify_hashes=True,
        expected_hashes=(renderer.vocab.hash, renderer.catalog.hash),
        name="teacher-banned-diag",
        transport="stdio",
    )
    totals = {
        "decisions": 0,
        "combat": 0,
        "banned_mass_sum": 0.0,
        "banned_mass_nonzero": 0,
        "top_is_banned": 0,
        "candidate_changed": 0,
    }
    with baseline._host_process_cls(host_config) as host:
        frame = host.reset(
            1000,
            [baseline.character_id],
            ascension=10,
            flags=int(baseline.model.reset_flags),
        )
        prev_action = -1
        req_id = 0
        while not frame.is_terminal and req_id < 500:
            req_id += 1
            _observation, labels = renderer.render(frame)
            kind = int(frame.gvals[G.KIND])
            kind_name = KIND_NAMES.get(kind, str(kind))
            response = engine.infer(
                req_id=req_id,
                game="teacher-banned-diag",
                frame_bytes=bytes(frame.payload),
                prev_action=prev_action,
                peek=False,
            )
            rows = response.get("actions", [])
            candidates = [
                item
                for item in rows
                if not item.get("banned") and float(item.get("prob", 0.0)) > 0.0
            ]
            if not candidates:
                candidates = list(rows)
            if not candidates:
                raise RuntimeError("teacher returned no selectable action")
            chosen = int(max(candidates, key=lambda item: item["prob"])["row"])
            if kind_name == "COMBAT":
                totals["combat"] += 1
                banned_mass = sum(
                    float(item.get("prob", 0.0))
                    for item in rows
                    if item.get("banned")
                )
                totals["banned_mass_sum"] += banned_mass
                if banned_mass > 1e-9:
                    totals["banned_mass_nonzero"] += 1
                if rows:
                    top = max(rows, key=lambda item: float(item.get("prob", 0.0)))
                    if top.get("banned"):
                        totals["top_is_banned"] += 1
                        if int(top["row"]) != chosen:
                            totals["candidate_changed"] += 1
            totals["decisions"] += 1
            frame = host.step(chosen)
            prev_action = chosen
    print(totals)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
