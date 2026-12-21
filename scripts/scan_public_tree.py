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

    # The index and worktree can have different bytes for the same path.
    def git(*args):
        return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL)

    def entries():
        return git("ls-files", "--stage", "-z")

    def checked_path(raw):
        path = Path(os.fsdecode(raw))
        if path.anchor or ".." in path.parts or not path.parts:
            raise ValueError("Invalid Git path")
        return path

    def scan(root, label):
        result = subprocess.run(
            [gitleaks_exe, "dir", ".", "--config", str(config_path), "--redact", "--no-banner",
             "--ignore-gitleaks-allow"], cwd=root, capture_output=True, timeout=300,
        )
        if result.returncode:
            raise RuntimeError(label + " scan failed")
        print("PASS:", label)

    history = subprocess.run(
        [gitleaks_exe, "git", ".", "--log-opts=--all HEAD", "--config", str(config_path),
         "--redact", "--no-banner", "--ignore-gitleaks-allow"], capture_output=True, timeout=600,
    )
    if history.returncode:
        print("History scan failed", file=sys.stderr)
        return 1
    print("PASS: history")
    snapshot = entries()
    if not snapshot:
        raise ValueError("Empty index")
    with tempfile.TemporaryDirectory() as folder:
        # Use cat-file, bypassing smudge filters, autocrlf and the working copy.
        root = Path(folder)
        with subprocess.Popen(["git", "cat-file", "--batch"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            try:
                for row in filter(None, snapshot.split(b"\0")):
                    meta, raw = row.split(b"\t", 1)
                    mode, oid, stage = meta.split()
                    if stage != b"0" or mode not in (b"100644", b"100755"):
                        raise ValueError("Unmerged entry, link or submodule")
                    target = root / checked_path(raw)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    proc.stdin.write(oid + b"\n")
                    proc.stdin.flush()
                    actual, kind, size = proc.stdout.readline().split()
                    if actual != oid or kind != b"blob":
                        raise ValueError("Unexpected Git object")
                    remaining = int(size)
                    with target.open("xb") as dest:
                        while remaining:
                            block = proc.stdout.read(min(remaining, 65536))
                            if not block:
                                raise EOFError()
                            dest.write(block)
                            remaining -= len(block)
                    if proc.stdout.read(1) != b"\n":
                        raise EOFError()
            finally:
                proc.stdin.close()
            if proc.wait(timeout=30):
                raise RuntimeError("Git extraction failed")
        scan(root, "Git index blobs")

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        paths = git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
        for raw in filter(None, paths.split(b"\0")):
            source = checked_path(raw)
            probe = cwd
            for component in source.parts:
                probe /= component
                if probe.is_symlink() or (probe.exists() and _is_reparse_or_link(probe)):
                    raise ValueError("Unsafe link")
            if not source.exists():
                if raw not in git("ls-files", "-d", "-z").split(b"\0"):
                    raise ValueError("Missing candidate")
                continue
            if not source.is_file() or not source.resolve().is_relative_to(cwd):
                raise ValueError("Invalid candidate")
            target = root / source
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        scan(root, "working files and untracked candidates")

    dist = cwd / "dist"
    if _is_reparse_or_link(dist) or not (dist / "index.html").is_file():
        raise ValueError("Production build required")
    def walk_error(error):
        raise error
    for parent, dirs, files in os.walk(dist, onerror=walk_error):
        for name in dirs + files:
            if _is_reparse_or_link(Path(parent) / name):
                raise ValueError("Build link")
        for name in files:
            artifact = Path(parent) / name
            if artifact.suffix == ".map" or any(token in artifact.read_bytes() for token in
                (b"SIRIUSOS_DB_", b"SIRIUSOS_TEST_DB_", b"SIRIUSOS_CSRF_SECRET_KEY")):
                raise ValueError("Unexpected build artifact")
    scan(dist, "production artifacts")
    if entries() != snapshot:
        raise ValueError("Index changed during scan")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        print("Security check failed:", type(error).__name__, file=sys.stderr)
        sys.exit(1)
