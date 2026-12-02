from pathlib import Path


WORKFLOW = Path(__file__).parents[2] / ".github" / "workflows" / "test.yml"


def test_pull_request_workflow_has_policy_checks_and_required_aggregate_gate():
    workflow = WORKFLOW.read_text(encoding="utf-8")

    assert "pull_request:" in workflow
    assert "policy:" in workflow
    assert "python tools/check_public_repo.py" in workflow
    assert "passed:" in workflow
    assert "name: ci passed" in workflow
    assert "needs: [backend, frontend, policy, dependency-review]" in workflow


def test_workflow_uses_read_only_permissions_and_pr_concurrency():
    workflow = WORKFLOW.read_text(encoding="utf-8")

    assert "permissions:" in workflow
    assert "contents: read" in workflow
    assert "concurrency:" in workflow
    assert "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in workflow
