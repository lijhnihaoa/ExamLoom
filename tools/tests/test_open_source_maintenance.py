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
