from pathlib import Path


ROOT = Path(__file__).parents[2]


def test_pull_request_template_requires_problem_verification_and_design_context():
    template = (ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md").read_text(encoding="utf-8")

    assert "## 变更内容" in template
    assert "## 为什么" in template
    assert "## 如何验证" in template
    assert "## 界面证据" in template
    assert "## 设计文档" in template
    assert "真实试卷" in template


def test_codeowners_assigns_repository_areas_to_maintainer():
    codeowners = (ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8")

    assert "* @lijhnihaoa" in codeowners
    assert "/backend/ @lijhnihaoa" in codeowners
    assert "/frontend/ @lijhnihaoa" in codeowners
    assert "/packaging/ @lijhnihaoa" in codeowners
    assert "/docs/ @lijhnihaoa" in codeowners


def test_contributing_guide_exposes_local_gate_and_branch_protection():
    guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")

    assert "python tools/check_public_repo.py" in guide
    assert "ci passed" in guide
    assert "分支保护" in guide
    assert "真实试卷" in guide


def test_design_index_links_contribution_and_review_design():
    index = (ROOT / "docs" / "README.md").read_text(encoding="utf-8")

    assert "contribution-and-review.md" in index


def test_contributing_guide_keeps_ai_review_optional():
    guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")

    assert "AI 辅助审核" in guide
    assert "API 密钥" in guide
    assert "不改变 `ci passed`" in guide
