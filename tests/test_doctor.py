from spire_rsi.config import load_config
from spire_rsi.doctor import run_doctor


def test_doctor_core_is_ready() -> None:
    report = run_doctor(load_config())
    core = [check for check in report.checks if check.category == "core"]
    assert core
    assert all(check.ok for check in core)
    assert report.ready_for_m0


def test_doctor_has_artifact_checks() -> None:
    report = run_doctor(load_config())
    names = {check.name for check in report.checks}
    assert "runtime:fast_native_runtime" in names
    assert "spire:vocab_dir" in names
    assert "llm:config" in names
