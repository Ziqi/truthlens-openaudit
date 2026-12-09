#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Deterministic ISO/IEC 5962:2021 (SPDX-2.3) JSON SBOM generator for truthlens-openaudit."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from truthlens_openaudit import __version__ as OPENAUDIT_VERSION  # noqa: E402

RELEASE_VERSION = "0.4.0rc1"
CREATED_UTC = "2026-12-09T00:00:00Z"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_spdx_document(
    *,
    pyz_sha256: str | None = None,
    wheel_sha256: str | None = None,
    sdist_sha256: str | None = None,
) -> dict[str, object]:
    release_base = f"https://github.com/Ziqi/truthlens-openaudit/releases/download/v{RELEASE_VERSION}"
    supplier = "Person: Ziqi Xiao (2196305+Ziqi@users.noreply.github.com)"
    copyright_text = "Copyright (c) 2026 Ziqi Xiao (@Ziqi)"

    pyz_pkg: dict[str, object] = {
        "SPDXID": "SPDXRef-Package-truthlens-openaudit",
        "name": "truthlens-openaudit",
        "versionInfo": RELEASE_VERSION,
        "packageFileName": "openaudit.pyz",
        "supplier": supplier,
        "originator": supplier,
        "downloadLocation": f"{release_base}/openaudit.pyz",
        "filesAnalyzed": False,
        "homepage": "https://github.com/Ziqi/truthlens-openaudit",
        "licenseConcluded": "MIT",
        "licenseDeclared": "MIT",
        "copyrightText": copyright_text,
        "primaryPackagePurpose": "APPLICATION",
        "summary": (
            "Zero-dependency deterministic scientific source-data verifier: exact GRIM/GRIMMER/SPRITE, "
            "ZIP/XXE-hardened OOXML linter, D3 benign reuse suppressor, T0 fingerprint snapshots, and MCP server."
        ),
        "externalRefs": [
            {
                "referenceCategory": "PACKAGE-MANAGER",
                "referenceType": "purl",
                "referenceLocator": f"pkg:pypi/truthlens-openaudit@{RELEASE_VERSION}",
            }
        ],
    }
    if pyz_sha256 is not None:
        pyz_pkg["checksums"] = [{"algorithm": "SHA256", "checksumValue": pyz_sha256}]

    wheel_pkg: dict[str, object] = {
        "SPDXID": "SPDXRef-Distribution-Wheel",
        "name": "truthlens-openaudit-wheel",
        "versionInfo": RELEASE_VERSION,
        "packageFileName": f"truthlens_openaudit-{RELEASE_VERSION}-py3-none-any.whl",
        "supplier": supplier,
        "downloadLocation": f"{release_base}/truthlens_openaudit-{RELEASE_VERSION}-py3-none-any.whl",
        "filesAnalyzed": False,
        "licenseConcluded": "MIT",
        "licenseDeclared": "MIT",
        "copyrightText": copyright_text,
        "primaryPackagePurpose": "LIBRARY",
    }
    if wheel_sha256 is not None:
        wheel_pkg["checksums"] = [{"algorithm": "SHA256", "checksumValue": wheel_sha256}]

    sdist_pkg: dict[str, object] = {
        "SPDXID": "SPDXRef-Distribution-Sdist",
        "name": "truthlens-openaudit-sdist",
        "versionInfo": RELEASE_VERSION,
        "packageFileName": f"truthlens_openaudit-{RELEASE_VERSION}.tar.gz",
        "supplier": supplier,
        "downloadLocation": f"{release_base}/truthlens_openaudit-{RELEASE_VERSION}.tar.gz",
        "filesAnalyzed": False,
        "licenseConcluded": "MIT",
        "licenseDeclared": "MIT",
        "copyrightText": copyright_text,
        "primaryPackagePurpose": "SOURCE",
    }
    if sdist_sha256 is not None:
        sdist_pkg["checksums"] = [{"algorithm": "SHA256", "checksumValue": sdist_sha256}]

    return {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": f"truthlens-openaudit-{RELEASE_VERSION}",
        "documentNamespace": f"https://github.com/Ziqi/truthlens-openaudit/spdx/truthlens-openaudit-{RELEASE_VERSION}",
        "creationInfo": {
            "created": CREATED_UTC,
            "creators": [supplier, "Tool: openaudit-spdx-generator-1.0"],
            "licenseListVersion": "3.25",
            "comment": (
                f"Deterministic SPDX 2.3 SBOM for truthlens-openaudit v{RELEASE_VERSION} "
                "(Python >=3.10 standard library only; zero external runtime dependencies)."
            ),
        },
        "packages": [pyz_pkg, wheel_pkg, sdist_pkg],
        "relationships": [
            {
                "spdxElementId": "SPDXRef-DOCUMENT",
                "relationshipType": "DESCRIBES",
                "relatedSpdxElement": "SPDXRef-Package-truthlens-openaudit",
            },
            {
                "spdxElementId": "SPDXRef-DOCUMENT",
                "relationshipType": "DESCRIBES",
                "relatedSpdxElement": "SPDXRef-Distribution-Wheel",
            },
            {
                "spdxElementId": "SPDXRef-DOCUMENT",
                "relationshipType": "DESCRIBES",
                "relatedSpdxElement": "SPDXRef-Distribution-Sdist",
            },
        ],
    }


def validate_spdx_document(
    doc: dict[str, object],
    *,
    require_dists: bool = False,
    pyz_path: Path | None = None,
    wheel_path: Path | None = None,
    sdist_path: Path | None = None,
) -> None:
    if RELEASE_VERSION != OPENAUDIT_VERSION:
        raise SystemExit(
            f"SPDX version mismatch: RELEASE_VERSION={RELEASE_VERSION!r} != __version__={OPENAUDIT_VERSION!r}"
        )
    required_top = {"spdxVersion", "dataLicense", "SPDXID", "name", "documentNamespace", "creationInfo", "packages"}
    missing = required_top - set(doc.keys())
    if missing:
        raise SystemExit(f"SPDX validation failed: missing top-level keys {sorted(missing)}")
    if doc.get("spdxVersion") != "SPDX-2.3" or doc.get("SPDXID") != "SPDXRef-DOCUMENT":
        raise SystemExit("Unexpected SPDX version or SPDXID")
    if require_dists:
        for label, p in (("pyz", pyz_path), ("wheel", wheel_path), ("sdist", sdist_path)):
            if p is None or not p.is_file():
                raise SystemExit(f"--require-dists failed: missing {label} artifact at {p}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate deterministic SPDX 2.3 JSON SBOM for truthlens-openaudit")
    ap.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "dist" / f"truthlens-openaudit-{RELEASE_VERSION}.spdx.json",
    )
    ap.add_argument("--verify-pyz", type=Path, default=REPO_ROOT / "dist" / "openaudit.pyz")
    ap.add_argument(
        "--wheel",
        type=Path,
        default=REPO_ROOT / "dist" / f"truthlens_openaudit-{RELEASE_VERSION}-py3-none-any.whl",
    )
    ap.add_argument(
        "--sdist",
        type=Path,
        default=REPO_ROOT / "dist" / f"truthlens_openaudit-{RELEASE_VERSION}.tar.gz",
    )
    ap.add_argument("--require-dists", action="store_true")
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()

    pyz_sha = _sha256_file(args.verify_pyz) if args.verify_pyz.is_file() else None
    wheel_sha = _sha256_file(args.wheel) if args.wheel.is_file() else None
    sdist_sha = _sha256_file(args.sdist) if args.sdist.is_file() else None

    doc = build_spdx_document(pyz_sha256=pyz_sha, wheel_sha256=wheel_sha, sdist_sha256=sdist_sha)
    if args.verify or args.require_dists:
        validate_spdx_document(
            doc,
            require_dists=args.require_dists,
            pyz_path=args.verify_pyz,
            wheel_path=args.wheel,
            sdist_path=args.sdist,
        )

    serialized = json.dumps(doc, indent=2, sort_keys=False) + "\n"
    if args.verify:
        second = json.dumps(
            build_spdx_document(pyz_sha256=pyz_sha, wheel_sha256=wheel_sha, sdist_sha256=sdist_sha),
            indent=2,
            sort_keys=False,
        ) + "\n"
        if serialized != second:
            raise SystemExit("SPDX serialization is not deterministic")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(serialized.encode("utf-8"))
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    mode_tag = "pyz+wheel+sdist" if (pyz_sha and wheel_sha and sdist_sha) else "partial"
    print(f"SPDX_2_3_OK version={RELEASE_VERSION} dists={mode_tag} sha256={digest} path={args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
