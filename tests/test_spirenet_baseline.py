from pathlib import Path

import pytest

from spire_rsi.baselines.spirenet import resolve_checkpoint


def test_resolve_checkpoint_by_character(tmp_path: Path) -> None:
    expected = tmp_path / "SILENT-s59r4-h18-v244774-ema.pt"
    expected.write_bytes(b"checkpoint")

    assert resolve_checkpoint(tmp_path, "silent") == expected


def test_resolve_checkpoint_refuses_missing_character(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="no checkpoint for REGENT"):
        resolve_checkpoint(tmp_path, "REGENT")


def test_resolve_checkpoint_honors_explicit_path(tmp_path: Path) -> None:
    explicit = tmp_path / "custom.pt"
    explicit.write_bytes(b"checkpoint")

    assert resolve_checkpoint(tmp_path, "IRONCLAD", explicit) == explicit.resolve()
