import hashlib
import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

from tools.tests.test_create_release_sbom import build_inputs


SCRIPT = Path(__file__).resolve().parents[1] / "check_release_sources.py"


def invoke(root, archive, installed, *args, version="1.2.0"):
    return subprocess.run([sys.executable, str(SCRIPT), "--root", str(root), "--version", version,
                           "--inventory", str(installed), "--archive", str(archive), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def candidate(root):
    installed = build_inputs(root)
    archive = root / "third-party.zip"
    materials = {"core/source.tar.gz": b"fixture source", "licenses/copyright.txt": b"fixture notice"}
    with ZipFile(archive, "w") as z:
        for path, content in materials.items():
            z.writestr(path, content)
    expected = {"core/source.tar.gz": hashlib.sha256(b"fixture source").hexdigest(),
                "licenses/copyright.txt": hashlib.sha256(b"fixture notice").hexdigest()}
    printed = invoke(root, archive, installed, "--print-inputs")
    assert printed.returncode == 0, printed.stderr
    inputs = json.loads(printed.stdout)
    assert {"cpython", "pypi", "npm", "gtk", "libreoffice", "mupdf", "vc_runtime", "review"} <= set(inputs)
    groups = {key: {"inventory_sha256": digest, "basis": "Verified fixture origin and terms.",
                    "materials": expected, "open_items": []} for key, digest in inputs.items()}
    policy = {"schema": 1, "version": "1.2.0", "groups": groups}
    review = root / "packaging/windows/offline/source-review.json"
    review.write_text(json.dumps(policy), encoding="utf-8")
    return archive, installed, review, policy


def test_reviewed_materials_match_installed_inventory_and_correct_zip_bytes(tmp_path):
    archive, installed, _, _ = candidate(tmp_path)
    result = invoke(tmp_path, archive, installed)
    assert result.returncode == 0, result.stderr


def test_app_patch_reuses_review_but_changed_production_integrity_requires_review(tmp_path):
    archive, installed, _, _ = candidate(tmp_path)
    lock = tmp_path / "frontend/package-lock.json"
    packages = json.loads(lock.read_bytes())
    packages["packages"][""]["version"] = "1.2.1"
    actual = json.loads(installed.read_bytes())

    def simulate_build():
        lock.write_text(json.dumps(packages), encoding="utf-8")
        actual["package_lock_sha256"] = hashlib.sha256(lock.read_bytes()).hexdigest()
        installed.write_text(json.dumps(actual), encoding="utf-8")
        return invoke(tmp_path, archive, installed, version="1.2.1")

    result = simulate_build()
    assert result.returncode == 0, result.stderr
    packages["packages"]["node_modules/parent/node_modules/@team/name"]["integrity"] = "sha512-" + "b" * 86 + "=="
    result = simulate_build()
    assert result.returncode != 0 and "npm" in result.stderr


def test_open_item_mismatch_and_uncovered_supplier_fail_closed(tmp_path):
    archive, installed, review, policy = candidate(tmp_path)
    policy["groups"]["gtk"]["open_items"] = ["Pango package recipe is missing"]
    policy["groups"]["npm"]["inventory_sha256"] = "f" * 64
    del policy["groups"]["mupdf"]
    review.write_text(json.dumps(policy), encoding="utf-8")
    result = invoke(tmp_path, archive, installed)
    assert result.returncode != 0
    assert "Pango" in result.stderr and "npm" in result.stderr and "mupdf" in result.stderr


def test_replacing_source_under_reviewed_name_fails_even_with_new_archive_checksum(tmp_path):
    archive, installed, _, _ = candidate(tmp_path)
    with ZipFile(archive, "w") as z:
        z.writestr("core/source.tar.gz", b"different")
        z.writestr("licenses/copyright.txt", b"fixture notice")
    result = invoke(tmp_path, archive, installed)
    assert result.returncode != 0 and "core/source.tar.gz" in result.stderr


def test_ambiguous_duplicate_or_traversing_zip_member_fails(tmp_path):
    archive, installed, _, _ = candidate(tmp_path)
    with ZipFile(archive, "a") as z:
        z.writestr("../notice.txt", b"not a safe archive member")
    result = invoke(tmp_path, archive, installed)
    assert result.returncode != 0 and "notice.txt" in result.stderr


def test_zip_refuses_extra_file_and_even_a_reviewed_local_instruction(tmp_path):
    archive, installed, review, policy = candidate(tmp_path)
    with ZipFile(archive, "a") as z:
        z.writestr("legal/notes.txt", b"not part of the reviewed attachment")
        z.writestr("private/CLAUDE.md", b"local instruction")
    policy["groups"]["review"]["materials"]["private/CLAUDE.md"] = hashlib.sha256(b"local instruction").hexdigest()
    review.write_text(json.dumps(policy), encoding="utf-8")
    result = invoke(tmp_path, archive, installed)
    assert result.returncode != 0
    assert "legal/notes.txt" in result.stderr and "private/CLAUDE.md" in result.stderr


def test_checks_licenses_shipped_from_the_tag_as_well_as_the_source_attachment(tmp_path):
    archive, installed, review, policy = candidate(tmp_path)
    notice = tmp_path / "packaging/windows/licenses/component-LICENSE.txt"
    notice.parent.mkdir()
    notice.write_bytes(b"upstream copyright and grant\n")
    policy["tag_notices"] = {notice.name: hashlib.sha256(notice.read_bytes()).hexdigest()}
    review.write_text(json.dumps(policy), encoding="utf-8")
    assert invoke(tmp_path, archive, installed).returncode == 0
    notice.write_bytes(b"incomplete grant\n")
    changed = invoke(tmp_path, archive, installed)
    assert changed.returncode != 0 and notice.name in changed.stderr
    notice.unlink()
    assert invoke(tmp_path, archive, installed).returncode != 0
