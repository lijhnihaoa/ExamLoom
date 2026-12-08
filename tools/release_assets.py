"""Build and independently verify the exact set of public release assets."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from zipfile import ZipFile


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def asset_names(tag):
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError(f"无效的版本 Tag：{tag}")
    prefix = f"ExamLoom-{tag[1:]}"
    binaries = [f"ExamLoom-Setup-{tag}.exe", f"{prefix}-source.zip"]
    extras = [f"{prefix}-inventory.json", f"{prefix}-sbom.spdx.json"]
    return binaries, extras, f"{prefix}-build-manifest.json"


def checksums(folder, names):
    return {name: sha256(folder / name) for name in names}


def prepare(folder, tag, commit, signed, run_url):
    binaries, extras, manifest_name = asset_names(tag)
    hashes = checksums(folder, binaries + extras)
    with ZipFile(folder / binaries[1]) as archive:
        if archive.comment.decode("ascii") != commit:
            raise ValueError("git archive 中的提交与构建提交不匹配")
    for name in binaries:
        sidecar = name + ".sha256"
        (folder / sidecar).write_bytes(f"{hashes[name]}  {name}\n".encode("ascii"))
        hashes[sidecar] = sha256(folder / sidecar)
    manifest = {"schema": 1, "tag": tag, "source_commit": commit, "target": "win32-x64",
                "authenticode": signed, "workflow_run": run_url, "assets_sha256": hashes}
    (folder / manifest_name).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return verify(folder, tag, commit)


def verify(folder, tag, commit):
    binaries, extras, manifest_name = asset_names(tag)
    names = binaries + extras + [name + ".sha256" for name in binaries]
    expected = set(names + [manifest_name])
    if {p.name for p in folder.iterdir()} != expected or not all((folder / n).is_file() for n in expected):
        raise ValueError("发布附件名称与预期不符")
    manifest = json.loads((folder / manifest_name).read_bytes())
    if (manifest["schema"], manifest["tag"], manifest["source_commit"]) != (1, tag, commit):
        raise ValueError("构建清单的版本或提交与 Tag 不符")
    hashes = checksums(folder, names)
    if manifest["assets_sha256"] != hashes:
        raise ValueError("附件 SHA-256 与构建清单不符")
    for name in binaries:
        if (folder / (name + ".sha256")).read_bytes() != f"{hashes[name]}  {name}\n".encode("ascii"):
            raise ValueError(f"校验文件与附件不匹配：{name}")
    return {**hashes, manifest_name: sha256(folder / manifest_name)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("prepare", "verify"):
        action = sub.add_parser(command)
        action.add_argument("folder", type=Path)
        action.add_argument("tag")
        action.add_argument("commit")
        if command == "prepare":
            action.add_argument("--signed", choices=["signed", "unsigned"], required=True)
            action.add_argument("--run-url", required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.folder, args.tag, args.commit, args.signed, args.run_url)
    else:
        verify(args.folder, args.tag, args.commit)