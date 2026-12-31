import json
import re
from pathlib import Path


ROOT = Path(__file__).parents[2]


def test_external_actions_are_pinned_to_full_commits():
    for workflow in (ROOT / ".github/workflows").glob("*.yml"):
        for action in re.findall(r"^\s*(?:-\s*)?uses:\s*([^\s#]+)", workflow.read_text("utf-8"), re.M):
            if not action.startswith("./"):
                assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", action), (workflow.name, action)


def test_imported_rule_requires_the_ci_check_emitted_by_github_actions():
    rules = json.loads((ROOT / ".github/rulesets/default-branch.json").read_bytes())["rules"]
    [gate] = [r for r in rules if r["type"] == "required_status_checks"]
    [check] = gate["parameters"]["required_status_checks"]
    assert check["integration_id"] == 15368
    assert f"name: {check['context']}\n" in (ROOT / ".github/workflows/test.yml").read_text("utf-8")


def test_no_obsolete_offline_kit_or_unused_dep_references():
    gitattributes = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "requirements-win-x64.lock" not in gitattributes
    assert "*.ps1 text eol=crlf" in gitattributes

    pyproject = (ROOT / "backend/pyproject.toml").read_text(encoding="utf-8")
    assert "pdfplumber" not in pyproject
    assert "structlog" not in pyproject

    spec = (ROOT / "packaging/windows/PaperSplitter.spec").read_text(encoding="utf-8")
    assert "pdfplumber" not in spec

    maintenance = (ROOT / "docs/design/open-source-maintenance.md").read_text(encoding="utf-8")
    assert "离线 kit" not in maintenance

    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for obsolete in ("pdfplumber", "pypdfium2", "DLL-SOURCES.md", "pdfium-notices.zip", "14.50.35719", "python-build-standalone"):
        assert obsolete not in notices, obsolete

    bump = (ROOT / "packaging/windows/bump-version.ps1").read_text(encoding="utf-8-sig")
    assert "File 推送 Tag" not in bump
