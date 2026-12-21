"""Entrypoint for `python -m app.cli <command>` owner, security, and storage administration."""

from __future__ import annotations

import sys

from app.cli import backup, owner_admin, storage


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "storage":
        return storage.main(args[1:])
    if args and args[0] == "backup":
        return backup.main(args[1:])
    return owner_admin.main(args)


if __name__ == "__main__":
    sys.exit(main())
