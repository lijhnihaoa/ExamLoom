"""Read the Windows build inventory and match its entries to the release checkout."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

SHA256 = re.compile(r"[0-9a-f]{64}")
REQUIREMENT = re.compile(r"([\w.-]+)==(\S+)\s+--hash=sha256:([0-9a-f]{64})(?:\s+#.*)?")
REVIEW_PATH = Path("packaging/windows/offline/source-review.json")


def canonical_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def fingerprint(value) -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _nonempty_mapping(inventory, key):
    values = inventory.get(key)
    if not isinstance(values, dict) or not values:
        raise ValueError(f"Missing or empty installed inventory: {key}")
    return values


def read_inventory(root: Path, inventory_path: Path, version: str):
    inventory = json.loads(inventory_path.read_bytes())
    lock_path = root / "frontend/package-lock.json"
    lock_bytes = lock_path.read_bytes()
    if hashlib.sha256(lock_bytes).hexdigest() != inventory.get("package_lock_sha256"):
        raise ValueError("Installed package_lock_sha256 differs from frontend/package-lock.json")
    npm_lock = json.loads(lock_bytes)["packages"]
    if npm_lock[""].get("version") != version:
        raise ValueError(f"Tag version {version} differs from the frontend lockfile")

    lock = root / "packaging/windows/offline/requirements-win-x64.lock"
    wheels = {}
    for line in lock.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = REQUIREMENT.fullmatch(line)
        if not match:
            raise ValueError(f"Expected a pinned wheel and SHA-256 in {lock.name}: {line}")
        name, version, sha = match.groups()
        key = canonical_name(name)
        if key in wheels:
            raise ValueError(f"Duplicate Python pin: {name}")
        wheels[key] = (version, sha)

    pypi = {}
    for name, version in _nonempty_mapping(inventory, "python_packages").items():
        key = canonical_name(name)
        if key in pypi:
            raise ValueError(f"Duplicate Python distribution: {name}")
        wheel_sha = wheels[key][1] if key in wheels and wheels[key][0] == version else ""
        pypi[key] = {"name": name, "version": version, "wheel_sha256": wheel_sha}

    npm = {}
    for location, version in _nonempty_mapping(inventory, "npm_packages").items():
        record = npm_lock.get(location)
        if not location.startswith("node_modules/") or not record or record.get("version") != version or record.get("dev"):
            raise ValueError(f"Installed production npm dependency does not match lockfile: {location} {version}")
        name = record.get("name") or location.rsplit("node_modules/", 1)[-1]
        npm[location] = {"name": name, "version": version, "license": record.get("license"),
                         "url": record.get("resolved"), "integrity": record.get("integrity")}

    for key in ("python", "mupdf_version", "libreoffice_buildid"):
        if not isinstance(inventory.get(key), str) or not inventory[key].strip():
            raise ValueError(f"Missing installed inventory: {key}")
    for key in ("gtk_dlls_sha256", "vc_runtime_dlls_sha256"):
        for name, sha in _nonempty_mapping(inventory, key).items():
            if not name.lower().endswith(".dll") or not SHA256.fullmatch(sha):
                raise ValueError(f"Invalid DLL fingerprint: {key}/{name}")
    if not SHA256.fullmatch(inventory.get("libreoffice_soffice_sha256", "")):
        raise ValueError("Invalid libreoffice_soffice_sha256")
    if not isinstance(inventory.get("review"), list) or not all(isinstance(s, str) for s in inventory["review"]):
        raise ValueError("Missing inventory review items")

    groups = {
        "cpython": inventory["python"],
        "pypi": pypi,
        "npm": {path: {key: item[key] for key in ("name", "version", "integrity", "license")}
                for path, item in npm.items()},
        "mupdf": {"version": inventory["mupdf_version"], "binding": pypi.get("pymupdf")},
        "libreoffice": {"buildid": inventory["libreoffice_buildid"], "soffice_sha256": inventory["libreoffice_soffice_sha256"]},
        "gtk": inventory["gtk_dlls_sha256"],
        "vc_runtime": inventory["vc_runtime_dlls_sha256"],
        "review": sorted(inventory["review"]),
    }
    if "pypdfium2" in pypi:
        groups["pdfium"] = pypi["pypdfium2"]
    return inventory, pypi, npm, {key: fingerprint(group) for key, group in groups.items()}
