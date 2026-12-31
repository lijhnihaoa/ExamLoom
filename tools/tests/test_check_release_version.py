import json
from pathlib import Path

import pytest

from tools import publish_release
from tools.check_release_version import parse_tag, read_versions, validate_release


ROOT = Path(__file__).parents[2]
VERSION = "1.2.0"


def write_checkout(root: Path, version: str = VERSION) -> None:
    (root / "backend/paper_splitter").mkdir(parents=True)
    (root / "frontend").mkdir()
    (root / "backend/pyproject.toml").write_text(
        f'[project]\nname = "paper-splitter"\nversion = "{version}"\n',
        encoding="utf-8",
    )
    (root / "backend/paper_splitter/__init__.py").write_text(
        f'__version__ = "{version}"\n', encoding="utf-8"
    )
    (root / "frontend/package.json").write_text(
        json.dumps({"name": "frontend", "version": version}), encoding="utf-8"
    )
    (root / "frontend/package-lock.json").write_text(
        json.dumps(
            {
                "name": "frontend",
                "version": version,
                "lockfileVersion": 3,
                "packages": {"": {"name": "frontend", "version": version}},
            }
        ),
        encoding="utf-8",
    )
    (root / "packaging/windows").mkdir(parents=True)
    (root / "packaging/windows/installer.iss").write_text(
        f'#define AppVersion "{version}"\n', encoding="utf-8"
    )


def test_validate_release_accepts_matching_checkout(tmp_path: Path):
    write_checkout(tmp_path)

    assert validate_release(tmp_path, "v1.2.0") == VERSION
    assert set(read_versions(tmp_path)) == {
        "backend/pyproject.toml",
        "backend/paper_splitter/__init__.py",
        "frontend/package.json",
        "frontend/package-lock.json",
        "packaging/windows/installer.iss",
    }


def test_validate_release_rejects_mismatched_lockfile_package_version(tmp_path: Path):
    write_checkout(tmp_path)
    path = tmp_path / "frontend/package-lock.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["packages"][""]["version"] = "1.2.1"
    path.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError, match="frontend/package-lock.json"):
        validate_release(tmp_path, "v1.2.0")


@pytest.mark.parametrize("tag", ["1.2.0", "v1.2", "v1.2.0-rc.1", "V1.2.0"])
def test_parse_tag_rejects_non_release_tags(tag: str):
    with pytest.raises(ValueError, match="Tag"):
        parse_tag(tag)


@pytest.mark.parametrize(
    ("relative_path", "old", "new"),
    [
        ("backend/pyproject.toml", 'version = "1.2.0"', 'version = "1.2.1"'),
        (
            "backend/paper_splitter/__init__.py",
            '__version__ = "1.2.0"',
            '__version__ = "1.2.1"',
        ),
        ("frontend/package.json", '"version": "1.2.0"', '"version": "1.2.1"'),
        ("frontend/package-lock.json", '"version": "1.2.0"', '"version": "1.2.1"'),
        (
            "packaging/windows/installer.iss",
            '#define AppVersion "1.2.0"',
            '#define AppVersion "1.2.1"',
        ),
    ],
)
def test_validate_release_names_each_mismatched_source(
    tmp_path: Path, relative_path: str, old: str, new: str
):
    write_checkout(tmp_path)
    path = tmp_path / relative_path
    path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")

    with pytest.raises(ValueError, match=relative_path.replace("/", r"[\\/]")):
        validate_release(tmp_path, "v1.2.0")


def test_validate_release_accepts_utf8_bom_version_files(tmp_path: Path):
    write_checkout(tmp_path, "1.2.1")
    for rel in (
        "backend/pyproject.toml",
        "backend/paper_splitter/__init__.py",
        "frontend/package.json",
        "frontend/package-lock.json",
        "packaging/windows/installer.iss",
    ):
        path = tmp_path / rel
        path.write_text(path.read_text(encoding="utf-8"), encoding="utf-8-sig")

    assert validate_release(tmp_path, "v1.2.1") == "1.2.1"


def test_publish_release_notes_extracts_current_version_from_changelog():
    current_version = read_versions(ROOT)["backend/pyproject.toml"]
    tag = f"v{current_version}"
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8-sig")
    notes = publish_release.release_notes(tag, "a" * 40, False, changelog)
    assert not notes.startswith(f"下载 ExamLoom-Setup-{tag}.exe"), (
        f"CHANGELOG.md 缺少 {current_version} 章节正文，导致发布说明为空"
    )
    body = notes.split(f"\n\n下载 ExamLoom-Setup-{tag}.exe", 1)[0].strip()
    assert body, f"CHANGELOG.md 缺少 {current_version} 章节正文，导致发布说明为空"
