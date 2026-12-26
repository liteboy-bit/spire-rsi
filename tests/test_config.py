from pathlib import Path

from spire_rsi.config import load_config


def test_default_config_loads() -> None:
    cfg = load_config()
    assert cfg.project["name"] == "spire-rsi"
    assert cfg.runtime.reset_flags == 134216475
    assert cfg.runtime.expected_abi_version == 2
    assert cfg.eval.ascension == 10
    assert cfg.llm.temperature == 0.0


def test_llm_env_overrides(monkeypatch) -> None:
    monkeypatch.setenv("SPIRE_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("SPIRE_LLM_MODEL", "test-model")
    monkeypatch.setenv("SPIRE_LLM_API_KEY_ENV", "TEST_API_KEY")
    monkeypatch.setenv("SPIRE_LLM_REASONING_EFFORT", "xhigh")
    monkeypatch.delenv("TEST_API_KEY", raising=False)

    cfg = load_config()

    assert cfg.llm.base_url == "https://example.invalid/v1"
    assert cfg.llm.model == "test-model"
    assert cfg.llm.api_key_env == "TEST_API_KEY"
    assert cfg.llm.reasoning_effort == "xhigh"


def test_spire_model_env_overrides(monkeypatch) -> None:
    monkeypatch.setenv("SPIRE_MODELS_DIR", "C:/models")
    monkeypatch.setenv("SPIRE_CHECKPOINT", "C:/models/ironclad.pt")

    cfg = load_config()

    assert cfg.spire.models_dir == Path("C:/models")
    assert cfg.spire.checkpoint == Path("C:/models/ironclad.pt")


def test_dsh_gateway_config_loads() -> None:
    cfg = load_config(
        Path(__file__).resolve().parents[1] / "configs" / "dsh-volcano-gateway.yaml"
    )

    assert cfg.llm.model == "deepseek-v4.1-flash"
    assert cfg.llm.reasoning_effort == "xhigh"
    assert cfg.runtime.reset_flags == 134216475
    assert cfg.eval.ascension == 10
