"""Run with Python on Windows. No operations on the caller's Git index."""
from pathlib import Path
import os
import secrets
import shutil
import string
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def exercise(case):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        def git(*args):
            subprocess.run(["git", *args], cwd=root, check=True, env=env, capture_output=True)
        git("init", "-b", "fixture")
        git("config", "user.name", "Test Runner")
        git("config", "user.email", "fixture@example.invalid")
        git("config", "commit.gpgsign", "false")
        for name in (".gitignore", ".gitleaks.toml", "scripts/verify_repo_security.ps1", "scripts/scan_public_tree.py"):
            (root/name).parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT/name, root/name)
        (root/"dist").mkdir()
        (root/"dist/index.html").write_text("<html></html>")
        sample = root/"space \u03bb.txt"
        sample.write_text("clean")
        git("add", ".")
        git("commit", "-m", "clean")
        value = "ghp_" + "".join(secrets.choice(string.ascii_letters+string.digits) for _ in range(36))
        payload = "api_key = '" + value + "'"
        flags = []
        if case == "index":
            sample.write_text(payload)
            git("add", ".")
            sample.write_text("clean")
        elif case == "rename":
            git("mv", sample.name, "renamed fixture.txt")
            (root/"renamed fixture.txt").write_text("clean")
        elif case == "delete":
            git("rm", sample.name)
        elif case == "binary":
            (root/"binary.dat").write_bytes(bytes(range(256))*2)
            git("add", "binary.dat")
        elif case == "working":
            sample.write_text(payload)
        elif case == "candidate":
            (root/"new.txt").write_text(payload)
        elif case == "allowed-path":
            path = root/"backend/tests/test_auth_rate_limits_csrf_cors_and_logging.py"
            path.parent.mkdir(parents=True)
            path.write_text(payload)
        elif case in ("history", "ignored", "branch", "tag"):
            git("switch", "-c", "other")
            sample.write_text(payload)
            git("add", ".")
            git("commit", "-m", "fixture")
            if case in ("history", "ignored"):
                git("rm", sample.name)
                if case == "ignored":
                    with (root/".gitignore").open("a",encoding="utf8") as f:
                        f.write("\n*.txt\n")
                git("commit", "-am", "remove")
            else:
                if case == "tag":
                    git("tag", "isolated")
                git("switch", "fixture")
                if case == "tag":
                    git("branch", "-D", "other")
        elif case == "dist":
            (root/"dist/index.html").write_text(payload)
        elif case == "invalid":
            (root/".gitleaks.toml").write_text("[broken")
        elif case == "skipped":
            flags = ["-SkipGitleaks"]
        elif case == "missing":
            env["PATH"] = os.pathsep.join(x for x in env["PATH"].split(os.pathsep)
                                           if not (Path(x)/"gitleaks.exe").exists())
        elif case in ("interrupted","unexpected"):
            code = -1073741510 if case == "interrupted" else 17
            (root/"gitleaks.cmd").write_text("@echo off\nif %1==version (echo 8.30.1 & exit /b 0)\nexit /b "+str(code))
            env["PATH"] = tmp + os.pathsep + env["PATH"]
        result = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-File",
            "scripts/verify_repo_security.ps1", *flags], cwd=root,env=env,capture_output=True,timeout=90)
        output = result.stderr + result.stdout
        if value.encode() in output or (result.returncode == 0) != (case in ("clean","rename","delete","binary")):
            raise RuntimeError("Gate regression: " + case)
        if case == "index" and (b"PASS: history" not in output or b"PASS: Git index blobs" in output):
            raise RuntimeError("Index case failed at unexpected stage")
        print(case, result.returncode, flush=True)


if __name__ == "__main__":
    for scenario in ("clean","rename","delete","binary","index","working","candidate","history","ignored","branch","tag","allowed-path",
                     "dist","invalid","missing","skipped","interrupted","unexpected"):
        exercise(scenario)
