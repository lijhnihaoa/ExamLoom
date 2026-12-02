import hashlib
import json
from zipfile import ZipFile

import pytest

from tools import publish_release
from tools.release_assets import asset_names, prepare, verify
from tools.unpack_release_kit import unpack

TAG = "v1.2.0"
COMMIT = "a" * 40


@pytest.fixture
def assets(tmp_path):
    folder = tmp_path / "assets"
    folder.mkdir()
    binaries, extras, _ = asset_names(TAG)
    (folder / binaries[0]).write_bytes(b"sample installer")
    for name in binaries[1:]:
        with ZipFile(folder / name, "w") as archive:
            archive.writestr("source", b"source")
            archive.comment = COMMIT.encode()
    for name in extras:
        (folder / name).write_text("{}", encoding="utf-8")
    source_sha = hashlib.sha256((folder / binaries[2]).read_bytes()).hexdigest()
    hashes = prepare(folder, TAG, COMMIT, "b" * 64, source_sha, "unsigned", "test")
    return folder, hashes


def test_downloaded_attachments_reject_missing_extra_or_changed_files(assets):
    folder, hashes = assets
    assert hashes == verify(folder, TAG, COMMIT)
    installer = folder / f"PaperSplitter-Setup-{TAG}.exe"
    renamed = installer.rename(folder / "other.exe")
    with pytest.raises(ValueError, match="名称"):
        verify(folder, TAG, COMMIT)
    renamed.rename(installer)
    installer.write_bytes(b"different build")
    with pytest.raises(ValueError, match="SHA-256"):
        verify(folder, TAG, COMMIT)


def test_release_retry_resumes_a_matching_draft_and_refuses_a_changed_published_binary(assets, monkeypatch):
    folder, hashes = assets
    release = {"id": 10, "tag_name": TAG, "draft": True, "assets": [],
               "body": f"<!-- PaperMaker release {TAG} {COMMIT} -->"}
    phases = []
    def gh(*args):
        if "--slurp" in args:
            return json.dumps([[release]])
        if args[:2] == ("release", "upload"):
            path = args[3]
            assert path.name not in (a["name"] for a in release["assets"])
            release["assets"].append({"name": path.name, "state": "uploaded", "digest": "sha256:" + hashes[path.name]})
            phases.append("upload")
            return ""
        if "PATCH" in args:
            assert len(release["assets"]) == len(hashes)
            release["draft"] = False
            phases.append("publish")
            return ""
        raise AssertionError(args)
    def api(endpoint):
        if "/git/ref/" in endpoint:
            return {"object": {"type": "tag", "sha": "annotated-tag"}}
        if "/git/tags/" in endpoint:
            return {"object": {"type": "commit", "sha": COMMIT}}
        return release
    monkeypatch.setattr(publish_release, "gh", gh)
    monkeypatch.setattr(publish_release, "api", api)
    first = next(iter(hashes))
    release["assets"].append({"name": first, "state": "uploaded", "digest": "sha256:" + hashes[first]})
    publish_release.publish(folder, TAG, COMMIT, "owner/repo", "")
    assert phases == ["upload"] * (len(hashes)-1) + ["publish"]
    phases.clear()
    publish_release.publish(folder, TAG, COMMIT, "owner/repo", "")
    assert not phases
    release["assets"][0]["digest"] = "sha256:" + "0" * 64
    with pytest.raises(ValueError, match="远端附件"):
        publish_release.publish(folder, TAG, COMMIT, "owner/repo", "")
    assert not phases


def test_kit_source_is_never_extracted_or_executed(tmp_path):
    archive = tmp_path / "kit.zip"
    with ZipFile(archive, "w") as bundle:
        bundle.writestr("source/packaging/windows/build.ps1", b"old project source")
        bundle.writestr("build.cmd", b"old build entry")
        bundle.writestr("KIT-INFO.json", json.dumps({"target": "win32-x64", "deps_sha256": {"item": "1"*64}}))
        bundle.writestr("deps/item", b"dependency")
    dest = tmp_path / "extracted"
    unpack(archive, dest)
    assert sorted(p.name for p in dest.iterdir()) == ["KIT-INFO.json", "deps"]
    assert (dest / "deps/item").read_bytes() == b"dependency"
