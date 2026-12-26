"""Verify the local SpireNet v2.2 artifacts before M0.

Usage:
    python scripts/check_artifacts.py
    python scripts/check_artifacts.py --root runtime

Exit code 0 only when every required file (vocab/catalog and six checkpoints) exists
and has the expected SHA-256. `fast_native_runtime.dll` is optional and reported
separately; it does not affect the exit code.
This script does not download anything and does not read credentials.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

VOCAB = {
    "vocab.json": (
        "runtime/vocab/spirenet-v2.2",
        "a6a7f3fac51541e404aaca4e13ded146d4f642fa353ca2480e8d37cab1ab4c77",
        104535,
    ),
    "catalog.json": (
        "runtime/vocab/spirenet-v2.2",
        "c97635b22832d751ebfddbe0856bd67aaaf82670565432e9020e1bd7430a5cf1",
        1584704,
    ),
    "fair-localization-eng.json": (
        "runtime/vocab/spirenet-v2.2",
        "dae3f5c34f045ef580fe2ae7731383d3eae8831fa8363829cca35f47e63373b2",
        651467,
    ),
}

CHECKPOINTS = {
    "IRONCLAD-s49r4-h18-v97070-ema.pt": (
        "c79ee4cafc1fa5939378eabb4855670184c4fb885fea640bbd6e367475a60222",
        81839619,
    ),
    "SILENT-s59r4-h18-v244774-ema.pt": (
        "a9637cc156e593df3516bb838cb0419f587d638efc31b201f68efeeb9175c96c",
        81661535,
    ),
    "REGENT-s58r4-h15-v64618-ema.pt": (
        "d8a02d6ed8370731739ac248924414367459fa8af1c27417aafcd4839eafd2b7",
        81504409,
    ),
    "NECROBINDER-s50r4-h12-v107696-ema.pt": (
        "db5b4ef330d0ef63f8ec53ec2eb7ad482ee8f5698b85a9b84c4bf5827fd02b6b",
        81693321,
    ),
    "DEFECT-s48d12-h15-v104813-ema.pt": (
        "7ccd0b179b1835032d69410c169a5781e6501cc06481e1cb747172b28cf1225f",
        111560593,
    ),
    "FOOL-s44fr4-h15-v255133-ema.pt": (
        "579f2cad5bc2076ba39a35d7050fe924ad33d67e2e74370f56037322ac9d52c0",
        81809003,
    ),
}


@dataclass(frozen=True)
class Result:
    name: str
    path: str
    status: str
    detail: str
    required: bool = True


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_file(name: str, path: Path, expected_hash: str, expected_size: int) -> Result:
    if not path.is_file():
        return Result(name, str(path), "missing", "file not found")
    size = path.stat().st_size
    if size != expected_size:
        return Result(name, str(path), "error", f"size {size}, expected {expected_size}")
    actual = sha256(path)
    if actual != expected_hash:
        return Result(name, str(path), "error", f"sha256 {actual}, expected {expected_hash}")
    return Result(name, str(path), "ok", f"{size} bytes, sha256 ok")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="repository root")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    root = args.root.resolve()
    results: list[Result] = []
    for name, (relative, expected_hash, expected_size) in VOCAB.items():
        results.append(check_file(name, root / relative / name, expected_hash, expected_size))
    for name, (expected_hash, expected_size) in CHECKPOINTS.items():
        path = root / "runtime/models/spirenet-v2.2" / name
        results.append(check_file(name, path, expected_hash, expected_size))

    runtime = Path("runtime/bin/fast_native_runtime.dll")
    runtime_path = root / runtime
    if runtime_path.is_file():
        runtime_detail = "present (ABI checked separately by doctor)"
    else:
        runtime_detail = (
            "not found (optional private accelerator; C# SpireHost is the default path)"
        )
    results.append(
        Result(
            "fast_native_runtime.dll",
            str(runtime_path),
            "ok" if runtime_path.is_file() else "missing",
            runtime_detail,
            required=False,
        )
    )

    all_ok = all(result.status == "ok" for result in results if result.required)
    if args.json:
        print(json.dumps({"ok": all_ok, "results": [asdict(r) for r in results]}, indent=2))
    else:
        for result in results:
            print(f"[{result.status:7}] {result.name}: {result.detail}")
        print(f"all_ok={all_ok}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
