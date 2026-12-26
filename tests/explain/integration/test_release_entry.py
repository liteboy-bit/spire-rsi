"""EX package integrity never grants a real consumer permission."""
import json

from spire_rsi.cli import main
from spire_rsi.explain.export import create_package
from spire_rsi.explain.knowledge import manual_entries


def test_no_actual_consumer_means_offline_research_only(tmp_path, capsys):
    ver = {k: "fixture" for k in ("game_build", "advisor_version", "codec", "resource_digest")}
    package = create_package("fixture-package", [manual_entries()[0]], ver)
    path = tmp_path / "package.json"
    path.write_text(json.dumps(package, ensure_ascii=False), encoding="utf8")
    assert main(["explain", "export", "--package", str(path)]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["research_status"] == "pass"
    assert result["consumer_status"] == "blocked" and not result["approved"]
    assert result["default_decision_authority"] == "SpireAdvisor"
    assert result["action"] == "disable_knowledge_keep_original"
