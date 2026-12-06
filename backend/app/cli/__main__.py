"""Entrypoint for `python -m app.cli <command>` owner & security administration."""

from __future__ import annotations

import sys

from app.cli.owner_admin import main

if __name__ == "__main__":
    sys.exit(main())
