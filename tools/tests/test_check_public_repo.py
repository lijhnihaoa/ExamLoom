from pathlib import Path

from tools.check_public_repo import check_design_index, check_markdown_links, check_paths


def test_check_paths_rejects_internal_and_local_ai_files():
    paths = [
        "private/notes.md",
        ".claude/settings.json",
        ".codex/config.toml",
        ".superpowers/session.md",
        "AGENTS.md",
        "CLAUDE.local.md",
        ".planning/release.md",
        "docs/notes.md",
        "test_paper/original.docx",
        "backend/tests/snapshots/private.md",
        "backend/.env.local",
        "docs/README.md",
    ]

    assert check_paths(paths) == paths[:-1]


def test_check_markdown_links_reports_missing_relative_target(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "README.md").write_text(
        "[存在](design/one.md) [缺失](design/missing.md)\n",
        encoding="utf-8",
    )
    (docs / "design").mkdir()
    (docs / "design" / "one.md").write_text("# 一篇设计\n", encoding="utf-8")

    errors = check_markdown_links(tmp_path, [docs / "README.md"])

    assert errors == ["docs/README.md: missing design/missing.md"]


def test_check_markdown_links_accepts_spaces_anchors_and_url_encoding(tmp_path):
    docs = tmp_path / "docs" / "design"
    docs.mkdir(parents=True)
    target = docs / "with space.md"
    target.write_text("# 目标\n", encoding="utf-8")
    source = docs / "source.md"
    source.write_text(
        "[编码](with%20space.md#section) [字面空格](<with space.md>#section)\n",
        encoding="utf-8",
    )

    assert check_markdown_links(tmp_path, [source]) == []


def test_check_markdown_links_allows_github_repository_routes_from_nested_docs(tmp_path):
    source = tmp_path / "docs" / "design" / "source.md"
    source.parent.mkdir(parents=True)
    source.write_text(
        "[问题](../../issues#open) [发布](../../releases)\n", encoding="utf-8",
    )

    assert check_markdown_links(tmp_path, [source]) == []


def test_check_design_index_requires_every_design_document(tmp_path):
    design = tmp_path / "docs" / "design"
    design.mkdir(parents=True)
    (tmp_path / "docs" / "README.md").write_text(
        "[已收录](design/one.md)\n", encoding="utf-8",
    )
    (design / "one.md").write_text("# 一篇设计\n", encoding="utf-8")
    (design / "two.md").write_text("# 另一篇设计\n", encoding="utf-8")

    errors = check_design_index(tmp_path)

    assert errors == ["docs/README.md: design index missing docs/design/two.md"]


def test_check_design_index_recurses_into_design_subdirectories(tmp_path):
    design = tmp_path / "docs" / "design"
    nested = design / "topic"
    nested.mkdir(parents=True)
    (tmp_path / "docs" / "README.md").write_text(
        "[嵌套文档](design/topic/with%20space.md#intro)\n", encoding="utf-8",
    )
    (nested / "with space.md").write_text("# 嵌套设计\n", encoding="utf-8")

    assert check_design_index(tmp_path) == []
