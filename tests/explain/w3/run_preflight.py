"""Read-only offline receipt generator for the documented legacy installation.

Run with PYTHONPATH=src; inputs are explicit; only the supplied ignored report directory is written.
A missing legacy fixture is recorded rather than substituted.
"""

import argparse
import json
import time
from pathlib import Path

from spire_rsi.explain.capture import read_reviewed_hud
from spire_rsi.explain.profiles import FLAGS, Invalid, sha_file
from spire_rsi.explain.sources import inspect, probe_live


def main():
    p = argparse.ArgumentParser()
    for name in ("install", "models", "python", "hud-dir", "out"):
        p.add_argument("--" + name, type=Path, required=True)
    opts = p.parse_args()
    out = opts.out.resolve()
    if not out.is_relative_to((Path.cwd() / "artifacts/explain").resolve()):
        raise SystemExit("select an ignored EX artifact directory")
    out.mkdir(exist_ok=True, parents=True)
    started = time.monotonic()
    checks = probe_live(opts.install, opts.models, opts.python)
    secs = round(time.monotonic() - started, 3)
    base = Path("vendor/spirenet/host").resolve()
    dist = base / "dist/20261226-145511-rsi-v22-calc6b"
    hp = {
        "source": "host_v0114",
        "game_build": "v0.114.0",
        "advisor_version": "1.7.4",
        "role": "IRONCLAD",
        "mode": "standard",
        "ascension": 10,
        "codec": "Calc6r4",
        "reset_flags": FLAGS,
        "files": {
            "host": {"path": str(dist / "SpireHost.exe")},
            "release": {"path": str(base / "game/release_info.json")},
            "assembly": {
                "path": str(base / "game/data_sts2_windows_x86_64/sts2.dll"),
                "sha256": "ddceb87905b6096deb7be975922e24a53992453675df26df545b1c46b1826c5d",
            },
        },
    }
    h = inspect(hp, "H")
    report = {
        "schema": "ex.source_receipt/1",
        "live_I": checks,
        "host_H": h,
        "I_elapsed_seconds": secs,
        "new_host_runs": 0,
        "matched_replay_frames": 0,
        "new_live_captures": 0,
        "llm_requests": 0,
        "cost": 0,
        "public_old": {},
    }
    # Reviewed display labels only; these opaque aliases are NOT canonical action/target IDs.
    inputs = [
        (
            "card-reward-visible-transcription.json",
            {
                "选牌 欺凌": "reward-x",
                "选牌 双重打击": "reward-y",
                "选牌 余烬": "reward-z",
                "跳过卡牌奖励": "skip",
            },
        ),
        (
            "map-active-visible-transcription.json",
            {
                "路线 中 · 未知（第3行）": "center",
                "路线 右 · 普通怪（第3行）": "right",
                "路线 左 · 普通怪（第3行）": "left",
            },
        ),
        ("map-preview-stale-hud.json", {}),
        ("map-visible-transcription.json", {}),
    ]
    for i, (name, labels) in enumerate(inputs):
        f = opts.hud_dir / name
        if not f.is_file():
            result = {"status": "blocked", "reason": "missing_legacy_transcription"}
        else:
            try:
                result = read_reviewed_hud(f, f"legacy-{i}", labels)
            except Invalid as exc:
                result = {"status": "fail", "reason": str(exc)}
            result["source_file_sha256"] = sha_file(f)
        report["public_old"][name] = result
    (out / "source-preflight.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "I": checks["status"],
                "H": h["status"],
                "I_elapsed_seconds": secs,
                "legacy_transcriptions": {n: r["status"] for n, r in report["public_old"].items()},
                "real_frame_replays": 0,
                "model_calls": 0,
            }
        )
    )


if __name__ == "__main__":
    main()
