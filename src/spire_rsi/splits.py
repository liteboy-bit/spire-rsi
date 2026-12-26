"""Seed inventory and access guard for the Spire RSI data splits.

The manifest is intentionally separate from candidate-generated artifacts.  Any
runner that samples evaluation seeds should go through :func:`load_data_splits`
and request its access level explicitly.  The sealed test range is rejected for
the RSI loop; it is available only to a caller that declares ``access="final"``.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SPLITS_PATH = REPO_ROOT / "configs" / "data-splits.yaml"
SPLIT_ALIASES = {"meta-train": "meta_train", "meta-val": "meta_val", "test": "test"}
SPLIT_ORDER = ("meta_train", "meta_val", "test")


class SealedSplitError(PermissionError):
    """Raised when the RSI loop tries to read the sealed final test split."""


@dataclass(frozen=True)
class SplitSpec:
    name: str
    start: int
    end: int
    purpose: str
    rsi_access: str
    sealed: bool = False

    def seeds(self) -> tuple[int, ...]:
        if self.start > self.end:
            raise ValueError(f"split {self.name}: start {self.start} > end {self.end}")
        return tuple(range(self.start, self.end + 1))

    @property
    def count(self) -> int:
        return self.end - self.start + 1


@dataclass(frozen=True)
class DataSplits:
    version: int
    split_id: str
    characters: tuple[str, ...]
    ascension: int
    mode: str
    diagnostic_seeds: tuple[int, ...]
    specs: Mapping[str, SplitSpec]

    def _spec(self, name: str) -> SplitSpec:
        canonical = SPLIT_ALIASES.get(name, name).replace("-", "_")
        try:
            return self.specs[canonical]
        except KeyError as exc:
            raise ValueError(f"unknown split {name!r}") from exc

    def seeds(self, name: str, *, access: str = "rsi") -> tuple[int, ...]:
        """Return a split's seeds; the sealed split requires ``access='final'``."""

        if access not in {"rsi", "final"}:
            raise ValueError("access must be 'rsi' or 'final'")
        spec = self._spec(name)
        if spec.sealed and access != "final":
            raise SealedSplitError(
                f"split {spec.name!r} is sealed; use access='final' only for the final report"
            )
        return spec.seeds()

    def train_val_seeds(self) -> tuple[int, ...]:
        """Return all seeds the RSI loop may use for training and validation."""

        return self.seeds("meta_train") + self.seeds("meta_val")

    def validate(self) -> None:
        if self.version < 1:
            raise ValueError("split manifest version must be >= 1")
        if not self.split_id.strip():
            raise ValueError("split_id must not be empty")
        if not self.characters:
            raise ValueError("at least one character is required")
        if self.ascension < 0:
            raise ValueError("ascension must be non-negative")
        if set(self.specs) != set(SPLIT_ORDER):
            raise ValueError(f"splits must be {SPLIT_ORDER}, got {tuple(self.specs)}")

        seen: dict[int, str] = {}
        for name in SPLIT_ORDER:
            spec = self.specs[name]
            if spec.name != name:
                raise ValueError(f"split key/name mismatch: {name!r} vs {spec.name!r}")
            if spec.rsi_access not in {"full", "results_only", "forbidden"}:
                raise ValueError(
                    f"split {name!r}: invalid rsi_access {spec.rsi_access!r}"
                )
            if name == "test" and not spec.sealed:
                raise ValueError("the test split must stay sealed")
            if spec.sealed and spec.rsi_access != "forbidden":
                raise ValueError("a sealed split must have rsi_access='forbidden'")
            for seed in spec.seeds():
                if seed in seen:
                    raise ValueError(
                        f"seed {seed} appears in both {seen[seed]} and {name}"
                    )
                seen[seed] = name
        for seed in self.diagnostic_seeds:
            if seed in seen:
                raise ValueError(f"diagnostic seed {seed} overlaps split {seen[seed]}")


def load_data_splits(path: str | Path | None = None) -> DataSplits:
    """Load and validate ``configs/data-splits.yaml``."""

    source = Path(path).expanduser() if path else DEFAULT_SPLITS_PATH
    raw = yaml.safe_load(source.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{source}: split manifest must be a mapping")
    raw_splits = raw.get("splits")
    if not isinstance(raw_splits, dict):
        raise ValueError(f"{source}: missing 'splits' mapping")

    specs: dict[str, SplitSpec] = {}
    for yaml_name, entry in raw_splits.items():
        canonical = SPLIT_ALIASES.get(str(yaml_name), str(yaml_name).replace("-", "_"))
        if not isinstance(entry, dict):
            raise ValueError(f"{source}: split {yaml_name!r} must be a mapping")
        specs[canonical] = SplitSpec(
            name=canonical,
            start=int(entry["start"]),
            end=int(entry["end"]),
            purpose=str(entry.get("purpose", "")),
            rsi_access=str(entry.get("rsi_access", "full")),
            sealed=bool(entry.get("sealed", False)),
        )

    result = DataSplits(
        version=int(raw.get("version", 1)),
        split_id=str(raw.get("split_id", "")),
        characters=tuple(str(value) for value in (raw.get("characters") or [])),
        ascension=int(raw.get("ascension", 10)),
        mode=str(raw.get("mode", "standard")),
        diagnostic_seeds=tuple(int(value) for value in (raw.get("diagnostic_seeds") or [])),
        specs=specs,
    )
    result.validate()
    return result


def iter_split_seeds(
    splits: DataSplits, name: str, *, access: str = "rsi"
) -> Iterator[int]:
    """Stream seeds without handing the sealed split to a training caller."""

    yield from splits.seeds(name, access=access)
