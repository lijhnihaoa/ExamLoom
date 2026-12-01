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
