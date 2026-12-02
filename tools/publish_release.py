"""Publish the verified files as one GitHub Release, leaving interrupted uploads in draft."""
import argparse
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

if __package__:
    from .release_assets import verify
else:
    from release_assets import verify


def gh(*args):
    return subprocess.check_output(["gh", *map(str, args)], text=True, encoding="utf-8").strip()


def api(endpoint):
    return json.loads(gh("api", endpoint))


def tag_commit(repo, tag):
    obj = api(f"repos/{repo}/git/ref/tags/{tag}")["object"]
    while obj["type"] == "tag":
        obj = api(f"repos/{repo}/git/tags/{obj['sha']}")["object"]
    if obj["type"] != "commit":
        raise ValueError("Tag 没有指向提交")
    return obj["sha"]


def release_notes(tag, commit, signed, changelog):
    version = re.escape(tag[1:])
    entry = re.search(rf"^## {version}(?![\d.])[^\n]*\n(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    changes = entry.group(1).strip() if entry else ""
    signature = "安装器已签署 Authenticode 签名。" if signed else "本版安装器未签署 Authenticode 签名。"
    return (f"{changes}\n\n下载 PaperSplitter-Setup-{tag}.exe，可在 Windows 10/11 x64 离线安装。"
            f"{signature}\n\n同页附安装器校验值、项目源码、第三方材料、组件清单和构建记录。"
            f"\n\n<!-- PaperMaker release {tag} {commit} -->\n").lstrip()


def missing_assets(remote, local):
    present = set()
    for asset in remote:
        name = asset["name"]
        if (name in present or name not in local or asset.get("state") != "uploaded"
                or asset.get("digest") != "sha256:" + local[name]):
            raise ValueError(f"远端附件与本次构建不符：{name}。已保留原附件。")
        present.add(name)
    return local.keys() - present


def publish(folder, tag, commit, repo, changelog):
    hashes = verify(folder, tag, commit)
    if tag_commit(repo, tag) != commit:
        raise ValueError("远端 Tag 的提交已变更")
    pages = json.loads(gh("api", "--paginate", "--slurp", f"repos/{repo}/releases?per_page=100"))
    matches = [release for page in pages for release in page if release["tag_name"] == tag]
    if len(matches) > 1:
        raise ValueError("存在多个同名 Release，请先核对草稿")
    if matches:
        release = matches[0]
        if not release["draft"]:
            if not missing_assets(release["assets"], hashes):
                print(f"{tag} 已发布，所有附件摘要一致。")
                return
            raise ValueError(f"{tag} 已发布，无法用重跑补写附件。")
        marker = f"<!-- PaperMaker release {tag} {commit} -->"
        if marker not in (release["body"] or ""):
            raise ValueError("已有其他来源的同名草稿，请先核对该草稿。")
    else:
        manifest = json.loads((folder / f"PaperMaker-{tag[1:]}-build-manifest.json").read_bytes())
        notes = release_notes(tag, commit, manifest["authenticode"] == "signed", changelog)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "notes.md"
            path.write_text(notes, encoding="utf-8")
            gh("release", "create", tag, "--repo", repo, "--target", commit, "--verify-tag", "--draft",
               "--title", f"PaperMaker {tag}", "--notes-file", path)
        # gh also resolves a new draft when the existing Git tag is annotated.
        release_id = gh("release", "view", tag, "--repo", repo, "--json", "databaseId", "--jq", ".databaseId")
        release = api(f"repos/{repo}/releases/{release_id}")
    endpoint = f"repos/{repo}/releases/{release['id']}"
    for name in sorted(missing_assets(release["assets"], hashes)):
        gh("release", "upload", tag, folder / name, "--repo", repo)
    if missing_assets(api(endpoint)["assets"], hashes) or tag_commit(repo, tag) != commit:
        raise ValueError("发布前核对未通过，已保留草稿。")
    gh("api", "--method", "PATCH", endpoint, "-F", "draft=false", "--silent")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("tag")
    parser.add_argument("commit")
    args = parser.parse_args()
    publish(args.folder, args.tag, args.commit, os.environ["GITHUB_REPOSITORY"],
            Path("CHANGELOG.md").read_text(encoding="utf-8"))
