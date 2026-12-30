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


def test_release_workflow_uses_archive_url_and_supply_chain_checks():
    workflow = (Path(__file__).parents[2] / ".github/workflows/release.yml").read_text(encoding="utf-8")
    assert "downloadarchive.documentfoundation.org/libreoffice/old/26.2.7.2/win/x86_64/LibreOffice_26.2.7.2_Win_x86-64.msi" in workflow
    assert "Get-FileHash -Algorithm SHA256" in workflow
    assert "WaitForExit(180000)" in workflow
    assert "is-6_4_3/Files/Languages/Unofficial/ChineseSimplified.isl" in workflow


def test_start_release_workflow_checks_changelog_and_pr_failure():
    workflow = (Path(__file__).parents[2] / ".github/workflows/start-release.yml").read_text(encoding="utf-8")
    assert "CHANGELOG.md" in workflow
    assert "statusCheckRollup" in workflow
    assert "mergeStateStatus" in workflow
