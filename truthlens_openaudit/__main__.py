# SPDX-FileCopyrightText: 2026 Ziqi Xiao (@Ziqi)
# SPDX-License-Identifier: MIT
"""Module execution entrypoint (`python -m truthlens_openaudit`)."""

from __future__ import annotations

from truthlens_openaudit.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
