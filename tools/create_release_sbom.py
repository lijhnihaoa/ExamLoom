"""Create an SPDX 2.3 SBOM from an installed Windows release's licenses/inventory.json."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

if __package__:
    from .release_inventory import REVIEW_PATH, read_inventory
else:
    from release_inventory import REVIEW_PATH, read_inventory


REPOSITORY_URL = "https://github.com/lijhnihaoa/PaperMaker-public"


def create_sbom(root: Path, version: str, output: Path, *, inventory: Path) -> None:
    actual, pypi, npm, fingerprints = read_inventory(root, inventory, version)
    review = root / REVIEW_PATH
    approved = json.loads(review.read_bytes()) if review.is_file() else {}
    groups = approved.get("groups", {}) if approved.get("schema") == 1 else {}

    def reviewed(key):
        item = groups.get(key, {})
        return item if item.get("inventory_sha256") == fingerprints.get(key) else {}

    app = "SPDXRef-PaperMaker"
    document_id = "SPDXRef-DOCUMENT"
    packages = []
    relationships = []

    def add(key, name, release=None, *, location=None, declared=None, sha=None, info=None, purl=None):
        label = re.sub(r"[^A-Za-z0-9.-]+", "-", name).strip("-")
        discriminator = hashlib.sha256(key.encode()).hexdigest()[:16]
        package_id = app if key == "application" else f"SPDXRef-{label}-{discriminator}"
        package = {"SPDXID": package_id, "name": name, "downloadLocation": location or "NOASSERTION",
                   "filesAnalyzed": False, "licenseDeclared": declared or "NOASSERTION",
                   "licenseConcluded": "AGPL-3.0-only" if key == "application" else "NOASSERTION",
                   "copyrightText": "NOASSERTION"}
        if release:
            package["versionInfo"] = release
        if sha:
            package["checksums"] = [{"algorithm": "SHA256", "checksumValue": sha}]
        if info:
            package["sourceInfo"] = info
        if purl:
            package["externalRefs"] = [{"referenceCategory": "PACKAGE-MANAGER", "referenceType": "purl",
                                        "referenceLocator": purl}]
        packages.append(package)
        relationships.append({"spdxElementId": document_id if key == "application" else app,
                              "relationshipType": "DESCRIBES" if key == "application" else "DEPENDS_ON",
                              "relatedSpdxElement": package_id})

    add("application", "PaperMaker", version, declared="AGPL-3.0-only",
        location=REPOSITORY_URL)
    for key, package in sorted(pypi.items()):
        add("pypi/" + key, package["name"], package["version"],
            purl=f"pkg:pypi/{key}@{package['version']}",
            info="Matched to the freeze inventory. Build wheel SHA-256: " + package["wheel_sha256"])
    for path, package in sorted(npm.items()):
        name, release = package["name"], package["version"]
        add("npm/" + path, name, release, location=package["url"], declared=package["license"],
            purl=f"pkg:npm/{quote(name, safe='/')}@{quote(release, safe='.-')}",
            info=f"Installed production dependency at {path}. The frontend build may omit unused code.")
    add("cpython", "CPython", actual["python"], declared="PSF-2.0")
    add("mupdf", "MuPDF", actual["mupdf_version"], declared="AGPL-3.0-only")
    office = reviewed("libreoffice")
    add("libreoffice", "LibreOffice", office.get("component_version") or actual["libreoffice_buildid"],
        info=f"Build ID {actual['libreoffice_buildid']}. soffice.exe SHA-256: {actual['libreoffice_soffice_sha256']}")
    if "pdfium" in fingerprints:
        engine = reviewed("pdfium")
        add("pdfium", "PDFium", engine.get("component_version"), location=engine.get("download_url"),
            sha=engine.get("dll_sha256"), info="Native PDF engine in the installed pypdfium2 distribution.")
    for group, label in (("gtk", "GTK Windows runtime"), ("vc_runtime", "Microsoft Visual C++ redistributable")):
        for name, digest in sorted(actual[group + "_dlls_sha256"].items()):
            add(f"{group}/{name}", name, reviewed(group).get("component_version") if group == "vc_runtime" else None,
                sha=digest, info=f"File fingerprint recorded by the Windows build ({label}).")

    document = {
        "spdxVersion": "SPDX-2.3", "dataLicense": "CC0-1.0", "SPDXID": document_id,
        "name": f"PaperMaker-{version}-windows-x64",
        "documentNamespace": f"{REPOSITORY_URL}/releases/v{version}/sbom/{uuid4()}",
        "creationInfo": {"created": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "creators": ["Tool: PaperMaker create_release_sbom.py"]},
        "comment": "Scope: wheel inputs matched by the freeze, installed production npm dependencies, identified "
                   "runtimes and measured DLLs. Statically linked libraries may need separate supplier records.",
        "packages": packages, "relationships": relationships,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--version", required=True)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        create_sbom(args.root, args.version, args.output, inventory=args.inventory)
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
