from pathlib import Path

import pytest

from spire_rsi.envs.native_batch_env import NativeBatchEnv


def test_native_env_reports_missing_binary(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        NativeBatchEnv(tmp_path / "fast_native_runtime.dll")
