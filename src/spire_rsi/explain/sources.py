"""Check trusted local profiles. Never resolve paths or execute code from imported bundles."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .profiles import FLAGS, H_FILES, I_FILES, SHA, WEIGHT, Invalid, sha_file, strict_json, versions


def inspect(manifest, capability):
    """Inspect explicit trusted-local operator input; imported manifests are NOT accepted here.

    'runtime' and 'host_observation' must be generated locally, not copied from a source bundle.
    Returns independent I/H status; checksum evidence alone never certifies an actual inference.
    """
    if capability not in ("I", "H"):
        raise Invalid("unknown_capability")
    if "members" in manifest:
        raise Invalid("portable_manifest_not_local_profile")
    checks = {}

    def mark(name, ok, reason, **observed):
        checks[name] = {
            "status": "pass" if ok else "blocked",
            "reason": None if ok else reason,
            **observed,
        }

    source = manifest.get("source")
    try:
        versions(source, manifest.get("game_build"), manifest.get("advisor_version"))
        mark("version", True, "")
    except Invalid:
        mark("version", False, "source_version_mismatch")
    expected = {
        "role": "IRONCLAD",
        "mode": "standard",
        "ascension": 10,
        "codec": "Calc6r4",
        "reset_flags": FLAGS,
    }
    if capability == "I":
        expected.update(device="cpu", precision="float32")
    else:
        mark("host_profile", source == "host_v0114", "v0114_patched_host_required")
    for key, want in expected.items():
        mark(
            key,
            manifest.get(key) == want,
            key + "_mismatch",
            expected=want,
            observed=manifest.get(key),
        )
    names = I_FILES if capability == "I" else H_FILES
    if capability == "I" and source == "live_capture_v0115":
        names = (*names, "removal")
    entries = manifest.get("files") or {}
    for name in names:
        spec = entries.get(name) or {}
        path = Path(spec["path"]).resolve() if spec.get("path") else None
        pin = spec.get("sha256") or ""
        reason = None
        actual = None
        if path is None or not path.exists():
            reason = "file_missing"
        elif not path.is_file():
            reason = "ambiguous_weight_directory" if name == "checkpoint" else "not_a_file"
        elif not SHA.fullmatch(pin):
            reason = "expected_digest_missing"
        elif name == "checkpoint" and path.name != WEIGHT:
            reason = "wrong_role_or_checkpoint"
        else:
            try:
                actual = sha_file(path)
                if actual != pin:
                    reason = "digest_mismatch"
                elif name in ("release", "advisor_manifest"):
                    metadata = strict_json(path.read_bytes())
                    want = manifest.get("game_build" if name == "release" else "advisor_version")
                    if not isinstance(metadata, dict) or metadata.get("version") != want:
                        reason = "metadata_version_mismatch"
            except (OSError, Invalid):
                reason = "resource_read_failed"
        mark(name, reason is None, reason, resolved=str(path) if path else None, sha256=actual)
    if capability == "I":
        runtime = manifest.get("runtime") or {}
        for k, want in {
            "role": "IRONCLAD",
            "dread": False,
            "device": "cpu",
            "dtype": "torch.float32",
            "weights": "ema",
            "version": 97070,
            "reset_flags": FLAGS,
        }.items():
            mark(
                "loaded_" + k,
                runtime.get(k) == want,
                "load_probe_missing_or_mismatch",
                expected=want,
                observed=runtime.get(k),
            )
        tables = runtime.get("tables") or []
        base = (
            "SEATS CARDS VARS CREATURES POWERS INTENTS RELICS POTIONS ORBS ARROWS "
            "MAP_NODES MAP_EDGES OPTIONS REFS CELLS ACTIONS"
        ).split()
        mark(
            "base_table_directory", tables == base, "base_table_directory_mismatch", observed=tables
        )
        mark(
            "loaded_checkpoint_digest",
            bool(checks["checkpoint"]["sha256"])
            and runtime.get("checkpoint_sha256") == checks["checkpoint"]["sha256"],
            "load_not_bound_to_checkpoint",
        )
    else:
        obs = manifest.get("host_observation") or {}
        for key, want in {
            "ascension": 10,
            "reset_flags": FLAGS,
            "codec": "Calc6r4",
            "mode": "standard",
            "game_build": "v0.114.0",
        }.items():
            mark("observed_" + key, obs.get(key) == want, "matched_host_observation_missing")
        for key in ("host_sha256", "public_digest"):
            mark(
                key,
                bool(SHA.fullmatch(str(obs.get(key, ""))))
                and (key != "host_sha256" or obs[key] == checks["host"]["sha256"]),
                "missing_or_unbound_host_evidence",
            )
    missing = [k for k, check in checks.items() if check["status"] != "pass"]
    return {
        "schema": "ex.preflight/1",
        "source": source,
        "capability": capability,
        "checks": checks,
        "missing": missing,
        "status": "blocked" if missing else "pass",
    }


def probe_live(install, models, python):
    """Local I probe for the pinned release and Ironclad EMA.

    No Host, remote request, client/game startup, frame inference or newly collected frames.
    """
    from .profiles import live_manifest

    profile = live_manifest(install, models)
    preliminary = inspect(profile, "I")
    if any(name in preliminary["missing"] for name in profile["files"]):
        return preliminary
    # A separate interpreter avoids binding a v1.7.4 process to the v1.9.0 module cache.
    program = """
import json, sys, hashlib
from pathlib import Path
mod, wk = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(mod / 'server'))
import infer, torch
from spire import schema
m = infer.load_model(wk, device=torch.device('cpu'), weights='ema', rules_mode='free',
                     vocab_dir=mod / 'vocab')
with wk.open('rb') as f: h = hashlib.file_digest(f, 'sha256').hexdigest()
assert m.ckpt_path.resolve() == wk.resolve()
print(json.dumps(dict(role=m.character, dread=m.is_dread, device=str(m.device),
                      dtype=str(next(m.net.parameters()).dtype), weights=m.weights,
                      version=m.version, reset_flags=m.ckpt_reset_flags, checkpoint_sha256=h,
                      tables=[item.name for item in schema.Table], torch=torch.__version__)))
"""
    mod = Path(install).resolve() / "mods/SpireAdvisor"
    try:
        p = subprocess.run(
            [
                str(Path(python).resolve()),
                "-I",
                "-B",
                "-c",
                program,
                str(mod),
                profile["files"]["checkpoint"]["path"],
            ],
            capture_output=True,
            timeout=90,
            check=True,
        )
        profile["runtime"] = json.loads(p.stdout.splitlines()[-1])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        preliminary["runtime_error"] = "isolated_cpu_load_failed"
        return preliminary
    out = inspect(profile, "I")
    out["runtime"] = profile["runtime"]
    out["frame_count"] = 0
    return out


if __name__ == "__main__":
    import argparse

    from .profiles import SOURCES

    parser = argparse.ArgumentParser(description="EX offline preflight; never starts a Host.")
    parser.add_argument("--install", type=Path)
    parser.add_argument("--models", type=Path)
    parser.add_argument("--python", type=Path)
    parser.add_argument("--local-host-profile", type=Path)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    if args.local_host_profile is not None:
        result = inspect(strict_json(args.local_host_profile.read_bytes()), "H")
    elif all((args.install, args.models, args.python)):
        result = probe_live(args.install, args.models, args.python)
    else:
        game, advisor = SOURCES["host_v0114"]
        base = args.repo.resolve() / "vendor/spirenet/host"
        dist = base / "dist/20261226-145511-rsi-v22-calc6b"
        paths = {
            "host": dist / "SpireHost.exe",
            "assembly": base / "game/data_sts2_windows_x86_64/sts2.dll",
            "release": base / "game/release_info.json",
        }
        files = {k: {"path": str(p)} for k, p in paths.items()}
        files["assembly"]["sha256"] = (
            "ddceb87905b6096deb7be975922e24a53992453675df26df545b1c46b1826c5d"
        )
        result = inspect(
            {
                "source": "host_v0114",
                "game_build": game,
                "advisor_version": advisor,
                "role": "IRONCLAD",
                "mode": "standard",
                "ascension": 10,
                "codec": "Calc6r4",
                "reset_flags": FLAGS,
                "files": files,
            },
            "H",
        )
    print(json.dumps(result, ensure_ascii=True))
    raise SystemExit(0 if result["status"] == "pass" else 2)
