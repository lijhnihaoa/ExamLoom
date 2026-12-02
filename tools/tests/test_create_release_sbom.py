import hashlib
import json
from pathlib import Path

import pytest

from tools.create_release_sbom import create_sbom


def build_inputs(root: Path):
    offline = root / "packaging/windows/offline"
    frontend = root / "frontend"
    offline.mkdir(parents=True)
    frontend.mkdir()
    (offline / "requirements-win-x64.lock").write_text(
        "my_library==1.2 --hash=sha256:" + "a" * 64 + "\n"
        "unused==1 --hash=sha256:" + "b" * 64 + "\n", encoding="utf-8"
    )
    lock = frontend / "package-lock.json"
    lock.write_text(json.dumps({"packages": {
        "": {"name": "frontend", "version": "1.2.0"},
        "node_modules/parent/node_modules/@team/name": {
            "version": "3.0", "license": "MIT", "resolved": "https://registry.npmjs.org/@team/name/-/name-3.0.tgz",
            "integrity": "sha512-" + "a" * 86 + "==",
        },
        "node_modules/unused": {"version": "1", "dev": True}
    }}), encoding="utf-8")
    inventory = {
        "python": "3.11.18", "mupdf_version": "1.27.2", "python_packages": {"My-Library": "1.2"},
        "npm_packages": {"node_modules/parent/node_modules/@team/name": "3.0"},
        "package_lock_sha256": hashlib.sha256(lock.read_bytes()).hexdigest(),
        "libreoffice_buildid": "a" * 40, "libreoffice_soffice_sha256": "b" * 64,
        "gtk_dlls_sha256": {"libpango.dll": "c" * 64},
        "vc_runtime_dlls_sha256": {"msvcp140.dll": "d" * 64}, "review": [],
    }
    installed = root / "installed.json"
    installed.write_text(json.dumps(inventory), encoding="utf-8")
    return installed


def test_sbom_describes_installed_inventory_and_distinguishes_native_fingerprints(tmp_path):
    installed = build_inputs(tmp_path)
    output = tmp_path / "sbom.json"
    create_sbom(tmp_path, "1.2.0", output, inventory=installed)
    document = json.loads(output.read_text(encoding="utf-8"))
    packages = {item["name"]: item for item in document["packages"]}
    assert document["spdxVersion"] == "SPDX-2.3"
    assert packages["My-Library"]["versionInfo"] == "1.2"
    assert packages["@team/name"]["licenseDeclared"] == "MIT"
    assert "unused" not in packages
    assert packages["CPython"]["versionInfo"] == "3.11.18"
    assert packages["MuPDF"]["versionInfo"] == "1.27.2"
    assert "a" * 40 in str(packages["LibreOffice"])
    assert packages["libpango.dll"]["checksums"] == [{"algorithm": "SHA256", "checksumValue": "c" * 64}]
    assert packages["msvcp140.dll"]["checksums"][0]["checksumValue"] == "d" * 64
    assert all("copyrightText" in p for p in packages.values())
    ids = [item["SPDXID"] for item in document["packages"]]
    assert len(ids) == len(set(ids))
    assert {r["relatedSpdxElement"] for r in document["relationships"]} >= set(ids)


@pytest.mark.parametrize(("field", "replacement"), [
    ("package_lock_sha256", "0" * 64),
    ("python_packages", {"My-Library": "9.0"}),
    ("npm_packages", {"node_modules/other": "3.0"}),
    ("gtk_dlls_sha256", {}),
])
def test_sbom_refuses_inconsistent_installed_inputs(tmp_path, field, replacement):
    installed = build_inputs(tmp_path)
    data = json.loads(installed.read_bytes())
    data[field] = replacement
    installed.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        create_sbom(tmp_path, "1.2.0", tmp_path / "sbom.json", inventory=installed)
