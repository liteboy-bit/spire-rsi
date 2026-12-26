"""Static EX source boundaries; no import-time model, client or filesystem access."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

SOURCES = {
    "host_v0114": ("v0.114.0", "1.7.4"),
    "live_capture_v0115": ("v0.115.0", "1.9.0"),
}
FLAGS = 134216475
WEIGHT = "IRONCLAD-s49r4-h18-v97070-ema.pt"
WEIGHT_DIGEST = "c79ee4cafc1fa5939378eabb4855670184c4fb885fea640bbd6e367475a60222"
VOCAB = "a6a7f3fac51541e404aaca4e13ded146d4f642fa353ca2480e8d37cab1ab4c77"
CATALOG = "c97635b22832d751ebfddbe0856bd67aaaf82670565432e9020e1bd7430a5cf1"
SHA = re.compile(r"[a-f0-9]{64}\Z")
CASE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
I_FILES = (
    "checkpoint",
    "infer",
    "decoder",
    "schema",
    "protocol",
    "vocab",
    "catalog",
    "localization",
    "release",
    "advisor_manifest",
)
H_FILES = ("host", "dist_manifest", "assembly", "release", "patch_manifest", "dependencies")
LIVE = {
    "checkpoint": WEIGHT_DIGEST,
    "vocab": VOCAB,
    "catalog": CATALOG,
    "infer": "01773991ddb1e380c42859cd3072a5df5e9782d0e409aec29d40508713c499c8",
    "protocol": "85d3fb0f9b4c05007c37f393766311fef82be7dcaba586f97d9585aa658b2c9b",
    "decoder": "79aab91270bfc29c184076fb75f2015fda919b1fba7b7a67a8b04cf93787d2d0",
    "schema": "44d35d770cfcf715e85cdf1c9df1432de006246ab873222dcfad2c12b7b11c04",
    "localization": "06200e3a94994feae0fcf635876dd9eefe3e27168b183b176626769147d685a8",
    "removal": "9ff1661896ff991946ed41f972488cc427789f4a3a8b671a48f692807d3de51f",
    "release": "6f51c48db6707250fccc0f7021dbd9b8175e2a4e80f298cb21b98f6549f08cf9",
    "advisor_manifest": "212aee21f39d1a2a9c8bd2eedc15cf3394a3125f7d36e5025c3195976b4d7cbf",
}


class Invalid(ValueError):
    """Classifiable EX failure. Never echo untrusted artifact contents."""


def sha_file(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def digest(obj):
    data = json.dumps(
        obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def strict_json(data):
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise Invalid("duplicate_json_key")
            out[key] = value
        return out

    def nonfinite(_):
        raise Invalid("nonfinite_number")

    def finite_float(s):
        import math

        n = float(s)
        return n if math.isfinite(n) else nonfinite(s)

    try:
        return json.loads(
            data.decode("utf-8"),
            object_pairs_hook=pairs,
            parse_constant=nonfinite,
            parse_float=finite_float,
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise Invalid("invalid_json") from exc


def versions(source, game, advisor):
    if source not in SOURCES or SOURCES[source] != (game, advisor):
        raise Invalid("source_version_mismatch")


def live_manifest(install, models):
    """Local operator input for I; explicit roots, no first-match or latest fallback."""
    base = Path(install)
    mod = base / "mods" / "SpireAdvisor"
    server = mod / "server"
    paths = {
        "checkpoint": Path(models) / WEIGHT,
        "infer": server / "infer.py",
        "decoder": server / "spire/proto.py",
        "schema": server / "spire/schema.py",
        "protocol": server / "protocol.py",
        "vocab": mod / "vocab/vocab.json",
        "catalog": mod / "vocab/catalog.json",
        "localization": mod / "vocab/fair-localization-eng.json",
        "removal": mod / "vocab/removal-ratings.json",
        "release": base / "release_info.json",
        "advisor_manifest": mod / "SpireAdvisor.json",
    }
    return {
        "source": "live_capture_v0115",
        "game_build": "v0.115.0",
        "advisor_version": "1.9.0",
        "role": "IRONCLAD",
        "mode": "standard",
        "ascension": 10,
        "codec": "Calc6r4",
        "device": "cpu",
        "precision": "float32",
        "reset_flags": FLAGS,
        "files": {k: {"path": str(p), "sha256": LIVE[k]} for k, p in paths.items()},
    }
