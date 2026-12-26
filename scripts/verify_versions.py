"""M0-07: verify the pinned SpireNet/SpireHost artifact set.

Checks the SpireHost dist, prepared STS2 game files, matching inference package,
vocab/catalog and six v2.2 checkpoints against recorded SHA-256 values.  This is
a local, read-only check; it never downloads artifacts or reads credentials.

Usage:
    $env:PYTHONPATH = "src"
    python scripts/verify_versions.py
    python scripts/verify_versions.py --json
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from check_artifacts import CHECKPOINTS, VOCAB, check_file

REPO_ROOT = Path(__file__).resolve().parents[1]
HOST_DIST = "vendor/spirenet/host/dist/20261226-145511-rsi-v22-calc6b"
HOST_FILES = {
    "SpireHost.exe": (
        "7abfd05ab9ea4190c84b16e8cdac7ea975c423fb8c9e579dfe0b4466ad450be3",
        145408,
    ),
    "SpireHost.dll": (
        "56775f8829daee8e77242d8d6acd7591a601ea22abe958ea56e15f750a1aa848",
        78336,
    ),
    "SpireHost.Core.dll": (
        "8aedd4b0efbd25a57a89afb3344b31c2057dd96363f80051cc62417182f4d986",
        144384,
    ),
    "SpireHost.Obs.dll": (
        "03d82380f76ab8601168e682b265deba2b58ac00cf168ccc782a5c2c70ff9218",
        1272320,
    ),
    "SpireHost.Driver.dll": (
        "1ffc16fe2b0beb679ffcaabbaf9a125b4b1b9636b6178d0ad4a591f574eed7e3",
        531968,
    ),
    "SpireHost.Driver.Combat.dll": (
        "c60077b907dcce5e429b77d28d8e38f8602ed0c18bd8f477698269b5406b15d8",
        305664,
    ),
    "SpireHost.Driver.Events.dll": (
        "5dab1196e803005eccc8228308278d03edcfd34dff5a1aeda0c29e375b0f1c17",
        142336,
    ),
    "SpireHost.Driver.Rooms.dll": (
        "ae216da96271c155c40d5fc52283b67f79b6ae74c43942137fcb01a94ef58615",
        186880,
    ),
    "dist.json": (
        "4015bc84893749f4c3ee8bf40f3fbf6f22760c6e55778a0c209b2f65f1bdfdda",
        36189,
    ),
    "vocab/vocab.json": (
        "a6a7f3fac51541e404aaca4e13ded146d4f642fa353ca2480e8d37cab1ab4c77",
        104535,
    ),
    "vocab/catalog.json": (
        "c97635b22832d751ebfddbe0856bd67aaaf82670565432e9020e1bd7430a5cf1",
        1584704,
    ),
}
GAME_FILES = {
    "sts2.dll": (
        "ddceb87905b6096deb7be975922e24a53992453675df26df545b1c46b1826c5d",
        10700288,
    ),
    "release_info.json": (
        "3a41b8d7982cd800a93b7363e5b3c11043d8acb0a0979ae717547675d17dfce1",
        151,
    ),
}
ADVISOR_FILES = {
    "infer.py": (
        "9d5e704e3d4cf00442c1ddb72effba4da79da20129a931298fe5e894a9dc95af",
        84292,
    ),
}
EXPECTED_META = {
    "game_version": "v0.114.0",
    "host_label": "rsi-v22-calc6b",
    "host_stamp": "20261226-145511",
    "reset_flags": 134216475,
    "reset_flags_hex": "0x7FFFB1B",
    "expected_abi_version": 2,
    "ascension": 10,
    "vocab_hash_hex": "0x82D83FD5",
    "catalog_hash_hex": "0x94BE17D6",
}


@dataclass(frozen=True)
class ManifestResult:
    name: str
    path: str
    status: str
    detail: str
    required: bool = True


def _dotnet_version(root: Path) -> str | None:
    candidates = [
        root.parent / "tools" / "dotnet" / "dotnet.exe",
        Path("dotnet"),
    ]
    for candidate in candidates:
        try:
            completed = subprocess.run(
                [str(candidate), "--version"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if completed.returncode == 0 and completed.stdout.strip():
            return completed.stdout.strip()
    return None


def _meta(root: Path) -> dict[str, Any]:
    game_meta = json.loads(
        (root / "vendor/spirenet/host/game/release_info.json").read_text(
            encoding="utf-8"
        )
    )
    dist_meta = json.loads((root / HOST_DIST / "dist.json").read_text(encoding="utf-8"))
    return {
        **EXPECTED_META,
        "game_commit": game_meta.get("commit"),
        "python": platform.python_version(),
        "dotnet": _dotnet_version(root),
        "host_driver_api_version": dist_meta.get("driver_api_version"),
        "vocab_version": dist_meta.get("vocab", {}).get("vocab_version"),
    }


def _check_group(
    root: Path,
    prefix: str,
    relative_dir: str,
    entries: dict[str, tuple[str, int]],
) -> list[ManifestResult]:
    results: list[ManifestResult] = []
    for name, (expected_hash, expected_size) in entries.items():
        path = root / relative_dir / name
        result = check_file(f"{prefix}/{name}", path, expected_hash, expected_size)
        results.append(
            ManifestResult(
                result.name,
                result.path,
                result.status,
                result.detail,
                result.required,
            )
        )
    return results


def verify(root: Path) -> list[ManifestResult]:
    results: list[ManifestResult] = []
    results += _check_group(root, "host", HOST_DIST, HOST_FILES)
    results += _check_group(root, "game", "vendor/spirenet/host/game", GAME_FILES)
    results += _check_group(
        root, "advisor", "vendor/spire-advisor-server", ADVISOR_FILES
    )
    for name, (relative, expected_hash, expected_size) in VOCAB.items():
        result = check_file(
            f"vocab/{name}",
            root / relative / name,
            expected_hash,
            expected_size,
        )
        results.append(
            ManifestResult(
                result.name,
                result.path,
                result.status,
                result.detail,
                result.required,
            )
        )
    for name, (expected_hash, expected_size) in CHECKPOINTS.items():
        result = check_file(
            f"checkpoint/{name}",
            root / "runtime/models/spirenet-v2.2" / name,
            expected_hash,
            expected_size,
        )
        results.append(
            ManifestResult(
                result.name,
                result.path,
                result.status,
                result.detail,
                result.required,
            )
        )
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    results = verify(root)
    ok = all(result.status == "ok" for result in results if result.required)
    payload = {
        "ok": ok,
        "meta": _meta(root),
        "results": [asdict(result) for result in results],
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for result in results:
            print(f"[{result.status:7}] {result.name}: {result.detail}")
        print(f"all_ok={ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
