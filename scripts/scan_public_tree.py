"""Scan the pending public tree without walking credentials, PG volumes, or private storage."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import secrets
import string
import stat
import subprocess
import sys
import tempfile


def _is_reparse_or_link(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        info = path.lstat()
    except OSError:
        return True
    return bool(getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: scan_public_tree.py <gitleaks_exe>", file=sys.stderr)
        return 2

    gitleaks_exe = sys.argv[1]
    cwd = Path.cwd().resolve()
    config_path = (cwd / ".gitleaks.toml").resolve()
    if not config_path.is_file():
        print("Missing .gitleaks.toml configuration.", file=sys.stderr)
        return 2

    # A global path allowlist can silently exclude a whole file despite an AND regex.
    with tempfile.TemporaryDirectory() as probe_root:
        fixture = Path(probe_root) / "backend/tests/test_auth_rate_limits_csrf_cors_and_logging.py"
        fixture.parent.mkdir(parents=True)
        for prefix in ("ghp_", ""):
            value = prefix + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(36))
            fixture.write_text(f"api_key = '{value}'", encoding="ascii")
            probe = subprocess.run(
                [gitleaks_exe, "dir", ".", "--config", str(config_path), "--redact",
                 "--no-banner", "--exit-code", "42"], cwd=probe_root, capture_output=True,
            )
            if probe.returncode != 42:
                print("Gitleaks synthetic detection check failed", file=sys.stderr)
                return 2

    paths = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    )

    with tempfile.TemporaryDirectory() as folder:
        stage_root = Path(folder)
        for raw_name in filter(None, paths.split(b"\0")):
            source = Path(os.fsdecode(raw_name))
            # Check source and every relative parent inside the repo for symlinks/junctions
            rel_parts = source.parts
            probe = cwd
            for part in rel_parts:
                probe = probe / part
                if probe.exists() and _is_reparse_or_link(probe):
                    print(f"Unsafe working tree link/reparse point: {source}", file=sys.stderr)
                    return 2
            if not source.exists():
                continue
            resolved = source.resolve()
            if not resolved.is_relative_to(cwd):
                print(f"Path escapes repository root: {source}", file=sys.stderr)
                return 2
            if not resolved.is_file():
                continue
            target = stage_root / source
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(resolved, target)

        return subprocess.call(
            [gitleaks_exe, "dir", ".", "--config", str(config_path), "--redact", "--no-banner"],
            cwd=stage_root,
        )


if __name__ == "__main__":
    raise SystemExit(main())
