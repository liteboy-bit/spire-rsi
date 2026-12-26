from spire_rsi.harness.schema import validate_artifact
from spire_rsi.interfaces import HarnessArtifact


def test_valid_artifact_passes() -> None:
    artifact = HarnessArtifact(
        version="seed-v0",
        kind="seed",
        content={"prompt": "pick the best legal action", "skills": []},
    )
    assert validate_artifact(artifact) == []


def test_forbidden_key_is_flagged() -> None:
    artifact = HarnessArtifact(
        version="bad-v0",
        content={"prompt": "x", "hidden_draw": [1, 2, 3]},
    )
    violations = validate_artifact(artifact)
    assert any("hidden_draw" in violation for violation in violations)
