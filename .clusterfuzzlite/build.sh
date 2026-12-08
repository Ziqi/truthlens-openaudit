#!/bin/bash -eu
# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT

SITE_PKGS="$(python3 -c 'import site; print(site.getsitepackages()[0])')"
cp -r "$SRC/truthlens-openaudit/truthlens_openaudit" "$SITE_PKGS/"
compile_python_fuzzer "$SRC/truthlens-openaudit/tests/fuzz_parsers.py"
