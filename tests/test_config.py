from spire_rsi.config import load_config


def test_default_config_loads() -> None:
    cfg = load_config()
    assert cfg.project["name"] == "spire-rsi"
    assert cfg.runtime.reset_flags == 268434203
    assert cfg.runtime.expected_abi_version == 2
    assert cfg.llm.temperature == 0.0
