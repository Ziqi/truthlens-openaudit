#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Bit-for-bit reproducible distribution builder (`openaudit.pyz`, PEP 427 `.whl`, PEP 625 `.tar.gz`).

Normalizes file ordering, line endings, permissions, UID/GID (`0:0`, empty `uname`/`gname`), and
timestamps via `SOURCE_DATE_EPOCH` (default `1767225600` = `2026-01-01T00:00:00Z`, gzip `mtime=0`)
using Python >=3.10 standard library only.
"""

from __future__ import annotations

import argparse
import base64
import datetime as _dt
import gzip
import hashlib
import io
import os
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from truthlens_openaudit import __version__ as OPENAUDIT_VERSION  # noqa: E402

DEFAULT_EPOCH = 1767225600  # 2026-01-01T00:00:00Z
SHEBANG = b"#!/usr/bin/env python3\n"
ENTRYPOINT_MAIN = (
    "# -*- coding: utf-8 -*-\n"
    "from truthlens_openaudit.cli import main\n"
    "if __name__ == '__main__':\n"
    "    raise SystemExit(main())\n"
).encode("utf-8")

PACKAGE_SUMMARY = (
    "Zero-dependency, deterministic scientific source-data verifier: exact 50-digit Decimal "
    "GRIM/GRIMMER/SPRITE, ZIP/XXE-hardened OOXML linter, D3 five-class benign reuse suppressor, "
    "T0 zero-copyright fingerprint snapshots, post-correction erratum gate, and read-only MCP server."
)
PACKAGE_KEYWORDS = (
    "scientific-integrity,source-data,grim,grimmer,sprite,ooxml,"
    "reproducibility,pre-submission-linter,mcp,model-context-protocol"
)
PACKAGE_CLASSIFIERS = (
    "Development Status :: 4 - Beta",
    "Intended Audience :: Science/Research",
    "Intended Audience :: Information Technology",
    "Programming Language :: Python :: 3",
    "Programming Language :: Python :: 3.10",
    "Programming Language :: Python :: 3.11",
    "Programming Language :: Python :: 3.12",
    "Programming Language :: Python :: 3.13",
    "Topic :: Scientific/Engineering",
    "Topic :: Security",
)
TEXT_NORMALIZE_SUFFIXES = {
    ".py",
    ".json",
    ".md",
    ".bib",
    ".toml",
    ".yml",
    ".yaml",
    ".cff",
    ".in",
    ".txt",
    ".pub",
    ".html",
}


def _fixed_epoch_and_zip_dt() -> tuple[int, tuple[int, int, int, int, int, int]]:
    raw = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    epoch = int(raw) if raw.isdigit() else DEFAULT_EPOCH
    dt = _dt.datetime.fromtimestamp(epoch, tz=_dt.timezone.utc)
    zip_dt = (max(dt.year, 1980), dt.month, dt.day, dt.hour, dt.minute, dt.second)
    return epoch, zip_dt


def _read_normalized_bytes(src: Path) -> bytes:
    data = src.read_bytes()
    if src.suffix.lower() in TEXT_NORMALIZE_SUFFIXES or src.name == "LICENSE":
        data = data.replace(b"\r\n", b"\n")
    return data


def _build_core_metadata_bytes() -> bytes:
    readme_text = (REPO_ROOT / "README.md").read_bytes().replace(b"\r\n", b"\n").decode("utf-8")
    lines = [
        "Metadata-Version: 2.4",
        "Name: truthlens-openaudit",
        f"Version: {OPENAUDIT_VERSION}",
        f"Summary: {PACKAGE_SUMMARY}",
        "Author: Ziqi Xiao",
        "License-Expression: MIT",
        "Project-URL: Homepage, https://github.com/Ziqi/truthlens-openaudit",
        "Project-URL: Repository, https://github.com/Ziqi/truthlens-openaudit",
        f"Keywords: {PACKAGE_KEYWORDS}",
    ]
    for clf in PACKAGE_CLASSIFIERS:
        lines.append(f"Classifier: {clf}")
    lines.extend(
        [
            "Requires-Python: >=3.10",
            "Description-Content-Type: text/markdown",
            "License-File: LICENSE",
            "",
            readme_text.rstrip("\n") + "\n",
        ]
    )
    return "\n".join(lines).encode("utf-8")


def _record_hash(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    b64 = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return f"sha256={b64}"


def _collect_safe_pkg_files(pkg_dir: Path) -> list[Path]:
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(pkg_dir, followlinks=False):
        cur_d = Path(dirpath)
        for d in list(dirnames):
            dp = cur_d / d
            if dp.is_symlink():
                raise RuntimeError(f"Refusing symbolic-link directory inside package tree: {dp}")
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__" and not d.startswith("."))
        for fname in sorted(filenames):
            if fname.startswith(".") or fname.endswith((".pyc", ".pyo")):
                continue
            fp = cur_d / fname
            if fp.is_symlink():
                raise RuntimeError(f"Refusing symbolic-link file inside package tree: {fp}")
            if fp.is_file() and fp.suffix == ".py":
                out.append(fp)
    return sorted(out, key=lambda p: p.relative_to(REPO_ROOT).as_posix())


def build_deterministic_pyz(out_path: Path) -> str:
    _epoch, zip_dt = _fixed_epoch_and_zip_dt()
    pkg_dir = REPO_ROOT / "truthlens_openaudit"
    source_files = _collect_safe_pkg_files(pkg_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        tmp_zip = Path(tmp.name)

    try:
        with zipfile.ZipFile(tmp_zip, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            main_info = zipfile.ZipInfo("__main__.py", date_time=zip_dt)
            main_info.compress_type = zipfile.ZIP_DEFLATED
            main_info.external_attr = 0o644 << 16
            main_info.create_system = 3
            zf.writestr(main_info, ENTRYPOINT_MAIN)

            for src in source_files:
                rel = src.relative_to(REPO_ROOT).as_posix()
                zinfo = zipfile.ZipInfo(rel, date_time=zip_dt)
                zinfo.compress_type = zipfile.ZIP_DEFLATED
                zinfo.external_attr = 0o644 << 16
                zinfo.create_system = 3
                zf.writestr(zinfo, _read_normalized_bytes(src))

        payload = SHEBANG + tmp_zip.read_bytes()
        out_path.write_bytes(payload)
        out_path.chmod(0o755)
        return hashlib.sha256(payload).hexdigest()
    finally:
        tmp_zip.unlink(missing_ok=True)


def build_deterministic_wheel(out_path: Path) -> str:
    _epoch, zip_dt = _fixed_epoch_and_zip_dt()
    pkg_dir = REPO_ROOT / "truthlens_openaudit"
    pkg_files = _collect_safe_pkg_files(pkg_dir)
    dist_info = f"truthlens_openaudit-{OPENAUDIT_VERSION}.dist-info"
    license_bytes = _read_normalized_bytes(REPO_ROOT / "LICENSE")
    metadata_bytes = _build_core_metadata_bytes()
    wheel_bytes = (
        "Wheel-Version: 1.0\n"
        "Generator: openaudit-reproducible-builder (1.0)\n"
        "Root-Is-Purelib: true\n"
        "Tag: py3-none-any\n\n"
    ).encode("utf-8")
    entry_points_bytes = (
        b"[console_scripts]\n"
        b"openaudit = truthlens_openaudit.cli:main\n"
        b"openaudit-mcp = truthlens_openaudit.mcp_server:main\n"
    )
    top_level_bytes = b"truthlens_openaudit\n"

    entries: list[tuple[str, bytes]] = []
    for src in pkg_files:
        entries.append((src.relative_to(REPO_ROOT).as_posix(), _read_normalized_bytes(src)))

    entries.extend(
        [
            (f"{dist_info}/licenses/LICENSE", license_bytes),
            (f"{dist_info}/METADATA", metadata_bytes),
            (f"{dist_info}/WHEEL", wheel_bytes),
            (f"{dist_info}/entry_points.txt", entry_points_bytes),
            (f"{dist_info}/top_level.txt", top_level_bytes),
        ]
    )

    record_lines = [f"{arc_path},{_record_hash(blob)},{len(blob)}" for arc_path, blob in entries]
    record_lines.append(f"{dist_info}/RECORD,,")
    entries.append((f"{dist_info}/RECORD", ("\n".join(record_lines) + "\n").encode("utf-8")))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for arc_path, blob in entries:
            zinfo = zipfile.ZipInfo(arc_path, date_time=zip_dt)
            zinfo.compress_type = zipfile.ZIP_DEFLATED
            zinfo.external_attr = 0o644 << 16
            zinfo.create_system = 3
            zf.writestr(zinfo, blob)

    raw_whl = buf.getvalue()
    out_path.write_bytes(raw_whl)
    return hashlib.sha256(raw_whl).hexdigest()


def _collect_sdist_source_files() -> list[Path]:
    explicit_top = (
        "CHANGELOG.md",
        "CITATION.cff",
        "CODE_OF_CONDUCT.md",
        "CONTRIBUTING.md",
        "GOVERNANCE.md",
        "KEYS.pub",
        "LICENSE",
        "MANIFEST.in",
        "README.md",
        "REUSE.toml",
        "SECURITY-INSIGHTS.yml",
        "SECURITY.md",
        "SECURITY_ASSURANCE_CASE.md",
        "VALIDATION_REPORT_CROSS_TOOL_STATISTICS.md",
        ".pre-commit-hooks.yaml",
        "action.yml",
        "docs/CLI_REFERENCE.md",
        "docs/observatory_v4.html",
        "docs/teaching_5_exercises.md",
        "glama.json",
        "pyproject.toml",
        "reproduce.py",
    )
    collected: set[Path] = set()
    for name in explicit_top:
        p = REPO_ROOT / name
        if p.is_symlink():
            raise RuntimeError(f"Refusing symbolic-link top-level file in sdist: {p}")
        if p.is_file():
            collected.add(p)

    collected.update(_collect_safe_pkg_files(REPO_ROOT / "truthlens_openaudit"))

    for sub, exts in (
        ("LICENSES", {".txt"}),
        ("benchmarks", {".json", ".md", ".py"}),
        ("examples", {".py", ".yml", ".yaml"}),
        ("paper", {".md", ".bib"}),
        ("provenance", {".json", ".txt", ".tsr"}),
        ("tests", {".py", ".json"}),
        ("scripts", {".py"}),
    ):
        base_d = REPO_ROOT / sub
        if base_d.is_symlink():
            raise RuntimeError(f"Refusing symbolic-link directory in sdist: {base_d}")
        if not base_d.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base_d, followlinks=False):
            cur_d = Path(dirpath)
            for d in list(dirnames):
                if (cur_d / d).is_symlink():
                    raise RuntimeError(f"Refusing symbolic-link subdirectory in sdist: {cur_d / d}")
            dirnames[:] = sorted(d for d in dirnames if d != "__pycache__" and not d.startswith("."))
            for fname in sorted(filenames):
                if fname.startswith(".") or fname.endswith((".pyc", ".pyo")):
                    continue
                f = cur_d / fname
                if f.is_symlink():
                    raise RuntimeError(f"Refusing symbolic-link file in sdist: {f}")
                if f.is_file() and f.suffix.lower() in exts:
                    collected.add(f)

    return sorted(collected, key=lambda item: item.relative_to(REPO_ROOT).as_posix())


def build_deterministic_sdist(out_path: Path) -> str:
    epoch, _zip_dt = _fixed_epoch_and_zip_dt()
    root_prefix = f"truthlens_openaudit-{OPENAUDIT_VERSION}"
    src_files = _collect_sdist_source_files()
    pkg_info_bytes = _build_core_metadata_bytes()

    file_map: dict[str, bytes] = {f"{root_prefix}/PKG-INFO": pkg_info_bytes}
    dir_set: set[str] = {root_prefix}

    for src in src_files:
        rel = src.relative_to(REPO_ROOT).as_posix()
        arc = f"{root_prefix}/{rel}"
        file_map[arc] = _read_normalized_bytes(src)
        parts = arc.split("/")
        for idx in range(1, len(parts)):
            dir_set.add("/".join(parts[:idx]))

    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode="w", format=tarfile.USTAR_FORMAT) as tf:
        for d_arc in sorted(dir_set):
            d_info = tarfile.TarInfo(name=d_arc)
            d_info.type = tarfile.DIRTYPE
            d_info.mode = 0o755
            d_info.uid = 0
            d_info.gid = 0
            d_info.uname = ""
            d_info.gname = ""
            d_info.mtime = epoch
            tf.addfile(d_info)

        for f_arc in sorted(file_map.keys()):
            blob = file_map[f_arc]
            f_info = tarfile.TarInfo(name=f_arc)
            f_info.type = tarfile.REGTYPE
            f_info.size = len(blob)
            f_info.mode = 0o644
            f_info.uid = 0
            f_info.gid = 0
            f_info.uname = ""
            f_info.gname = ""
            f_info.mtime = epoch
            tf.addfile(f_info, io.BytesIO(blob))

    gz_buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=gz_buf, compresslevel=9, mtime=0) as gzf:
        gzf.write(tar_buf.getvalue())

    sdist_bytes = gz_buf.getvalue()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(sdist_bytes)
    return hashlib.sha256(sdist_bytes).hexdigest()


def _verify_sdist_zero_host_metadata(sdist_path: Path) -> None:
    epoch, _ = _fixed_epoch_and_zip_dt()
    with tarfile.open(sdist_path, mode="r:gz") as tf:
        for member in tf.getmembers():
            if member.uid != 0 or member.gid != 0 or member.uname != "" or member.gname != "":
                raise SystemExit(f"Non-zero host UID/GID/uname leaked in {member.name}")
            if int(member.mtime) != epoch:
                raise SystemExit(f"Non-deterministic mtime in {member.name}: {member.mtime} != {epoch}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Build bit-for-bit reproducible truthlens-openaudit distributions")
    ap.add_argument("--output", type=Path, default=REPO_ROOT / "dist" / "openaudit.pyz")
    ap.add_argument("--all-dists", action="store_true", help="Build pyz, wheel, and sdist into --dist-dir")
    ap.add_argument("--dist-dir", type=Path, default=REPO_ROOT / "dist")
    ap.add_argument("--verify", action="store_true", help="Build twice and assert identical bit-for-bit SHA-256")
    args = ap.parse_args()

    if args.all_dists:
        dist_dir: Path = args.dist_dir
        pyz_out = dist_dir / "openaudit.pyz"
        whl_out = dist_dir / f"truthlens_openaudit-{OPENAUDIT_VERSION}-py3-none-any.whl"
        sdist_out = dist_dir / f"truthlens_openaudit-{OPENAUDIT_VERSION}.tar.gz"

        d_pyz = build_deterministic_pyz(pyz_out)
        d_whl = build_deterministic_wheel(whl_out)
        d_sdist = build_deterministic_sdist(sdist_out)

        if args.verify:
            _verify_sdist_zero_host_metadata(sdist_out)
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                if build_deterministic_pyz(td_p / pyz_out.name) != d_pyz:
                    raise SystemExit("Reproducibility check FAILED for openaudit.pyz")
                if build_deterministic_wheel(td_p / whl_out.name) != d_whl:
                    raise SystemExit(f"Reproducibility check FAILED for {whl_out.name}")
                if build_deterministic_sdist(td_p / sdist_out.name) != d_sdist:
                    raise SystemExit(f"Reproducibility check FAILED for {sdist_out.name}")
            print(f"REPRODUCIBLE_ALL_OK pyz={d_pyz} wheel={d_whl} sdist={d_sdist}")
        else:
            print(f"{d_pyz}  {pyz_out.name}")
            print(f"{d_whl}  {whl_out.name}")
            print(f"{d_sdist}  {sdist_out.name}")
        return 0

    digest1 = build_deterministic_pyz(args.output)
    if args.verify:
        with tempfile.TemporaryDirectory() as td:
            digest2 = build_deterministic_pyz(Path(td) / "openaudit_second.pyz")
        if digest1 != digest2:
            raise SystemExit(f"Reproducibility check FAILED: {digest1} != {digest2}")
        print(f"REPRODUCIBLE_OK sha256={digest1} path={args.output}")
    else:
        print(f"{digest1}  {args.output.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
