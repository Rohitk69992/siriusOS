"""Opt-in real process, browser and isolated database restart test."""

import json
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from app.auth.password import Argon2PasswordService
from app.auth.service import initialize_owner
from app.core.config import AppSecuritySettings


@pytest.mark.skipif(
    os.getenv("RUN_STORAGE_BROWSER") != "1", reason="requires Playwright and exclusive test cluster"
)
def test_storage_restart(clean_test_db, app_session_factory, test_settings, tmp_path):
    target = test_settings.resolve_target(use_app_role=True)
    assert (target.host, target.port, target.database) == ("127.0.0.1", 5436, "siriusos_test")
    backend = Path(__file__).resolve().parents[1]
    password = secrets.token_urlsafe(32)
    initialize_owner(
        app_session_factory,
        username="owner",
        display_name="Synthetic",
        password=password,
        confirm_password=password,
        password_service=Argon2PasswordService(),
        settings=AppSecuritySettings(environment="test"),
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    origin = "http://127.0.0.1:" + port
    env = dict(
        os.environ,
        SIRIUSOS_USE_TEST_DB="1",
        SIRIUSOS_ENVIRONMENT="test",
        SIRIUSOS_STORAGE_ROOT=str(tmp_path / "isolated"),
        SIRIUSOS_ALLOWED_ORIGINS=json.dumps([origin]),
    )
    state = {}
    for attempt in range(2):
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--port",
                port,
                "--host",
                "127.0.0.1",
                "--no-access-log",
            ],
            cwd=backend,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            for _ in range(150):
                assert server.poll() is None, "Test server failed to start"
                try:
                    if httpx.get(origin + "/api/v1/health", trust_env=False).is_success:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.2)
            else:
                pytest.fail("Server readiness timed out")
            if not attempt and os.getenv("RUN_STORAGE_RESOURCES") == "1":
                measure_resources(origin, password, tmp_path / "isolated", server.pid)
            if not attempt and os.getenv("RUN_STORAGE_BENCH") == "1":
                benchmark(origin, password, env, backend)
            for stage in ["initial"] if not attempt else ["application", "database"]:
                if stage == "database":
                    subprocess.run(
                        [
                            "powershell",
                            "-ExecutionPolicy",
                            "Bypass",
                            "-File",
                            str(backend.parent / "infrastructure/manage_local_pg.ps1"),
                            "-Mode",
                            "test",
                            "-Action",
                            "restart",
                        ],
                        capture_output=True,
                        check=True,
                        timeout=90,
                    )
                result = subprocess.run(
                    ["node", "tests/storage_browser.mjs"],
                    cwd=backend,
                    input=json.dumps(dict(state, origin=origin, password=password)),
                    text=True,
                    capture_output=True,
                    timeout=100,
                )
                if result.returncode:
                    # Do not echo browser state or credentials.
                    import re

                    failure = re.search(r"Error: ([a-zA-Z0-9 /_.-]{1,90})", result.stderr)
                    pytest.fail(failure[1] if failure else "Browser harness failed")
                state = json.loads(result.stdout)
                print(
                    stage, "bytes", state["bytes"], "firstPageMs", state["first"], "ranges", state["ranges"]
                )
                assert state["ranges"] > 0
        finally:
            server.terminate()
            server.wait(timeout=20)


def benchmark(origin, password, env, backend):
    import hashlib
    import statistics
    from time import perf_counter as clock

    with httpx.Client(base_url=origin + "/api/v1/", trust_env=False, timeout=60) as client:
        pre = client.get("auth/csrf").json()["csrf_token"]
        login = client.post(
            "auth/unlock", json={"password": password}, headers={"Origin": origin, "X-CSRF-Token": pre}
        )
        client.headers.update(
            {"Origin": origin, "X-CSRF-Token": login.raise_for_status().json()["csrf_token"]}
        )
        for size in [65536, 1048576, 8388608]:
            rows = []
            for i in range(6):
                data = bytes([65 + i]) * size
                start = clock()
                digest = hashlib.sha256(data).hexdigest()
                hashed = clock()
                files = {"file": ("synthetic.txt", data, "text/plain")}
                result = client.post("attachments/upload", files=files).raise_for_status().json()
                uploaded = clock()
                url = "attachments/" + result["id"]
                client.get(url).raise_for_status()
                meta = clock()
                with client.stream("GET", url + "/content") as response:
                    response.raise_for_status()
                    it = response.iter_bytes()
                    first = next(it)
                    ttfb = clock()
                    body = first + b"".join(it)
                downloaded = clock()
                part = client.get(url + "/content", headers={"Range": "bytes=0-4095"})
                ranged = clock()
                duplicate = client.post("attachments/upload", files=files).raise_for_status().json()
                done = clock()
                assert body == data and part.status_code == 206 and part.content == data[:4096]
                assert duplicate["fileObjectId"] == result["fileObjectId"] and result["contentHash"] == digest
                if i:
                    rows.append(
                        [
                            hashed - start,
                            uploaded - hashed,
                            meta - uploaded,
                            ttfb - meta,
                            downloaded - meta,
                            ranged - downloaded,
                            done - ranged,
                        ]
                    )
            print(
                "bench",
                size,
                [(round(statistics.median(x) * 1000, 2), round(max(x) * 1000, 2)) for x in zip(*rows)],
            )
        client.post("auth/logout").raise_for_status()
    for action in ("verify", "reconcile"):
        start = clock()
        report = subprocess.run(
            [sys.executable, "-m", "app.cli.storage", action],
            cwd=backend,
            env=env,
            capture_output=True,
            check=True,
        )
        print(action, round(clock() - start, 3), json.loads(report.stdout)["physicalBytes"])


@pytest.mark.skipif(
    os.getenv("RUN_WORKSPACE_E2E") != "1", reason="requires Playwright and isolated test database"
)
def test_workspace_e2e(clean_test_db, app_session_factory, test_settings, tmp_path):
    import shutil
    import threading

    import uvicorn
    from app.database.session import create_postgres_engine
    from app.main import create_app

    root = Path(__file__).resolve().parents[2]
    cfg = AppSecuritySettings(
        environment="test",
        storage_root=tmp_path / "workspace-test",
        allowed_origins=["http://127.0.0.1:4175"],
    )
    password = secrets.token_urlsafe(32)
    initialize_owner(
        app_session_factory,
        username="owner",
        display_name="Synthetic",
        password=password,
        confirm_password=password,
        password_service=Argon2PasswordService(),
        settings=cfg,
    )
    engine = create_postgres_engine(test_settings, use_app_role=True, use_test_db=True)
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(db_settings=test_settings, security_settings=cfg, engine=engine),
            host="127.0.0.1",
            port=8417,
            access_log=False,
            log_level="warning",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.1)
        assert server.started
        env = dict(os.environ, SIRIUSOS_E2E_BACKEND="1", SIRIUSOS_SYNTHETIC_OWNER=password)
        result = subprocess.run(
            [shutil.which("npm"), "run", "test:e2e", *(["--", "--grep", "Offline logout"] if os.getenv("OFFLINE_ONLY") else [])],
            env=env,
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf8",
            errors="replace",
            timeout=600,
        )
        for line in result.stdout.splitlines():
            if "siriusos.spec.ts:" in line or " passed" in line or " failed" in line:
                print(line.replace(password, "[redacted]")[:135])
        assert result.returncode == 0
        from sqlalchemy import select
        from app.models.owner import OwnerSession
        with app_session_factory() as session:
            latest = session.scalar(select(OwnerSession).order_by(OwnerSession.created_at.desc()).limit(1))
            assert latest is not None and latest.revoked_at is not None
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        engine.dispose()


def measure_resources(origin, password, root, pid):
    """Sample only the isolated Windows Uvicorn process and its staging directory."""
    from concurrent.futures import ThreadPoolExecutor
    import threading

    barrier = threading.Barrier(2, timeout=10)
    with httpx.Client(base_url=origin+"/api/v1/", trust_env=False, timeout=30) as client:
        pre = client.get("auth/csrf").json()["csrf_token"]
        login = client.post("auth/unlock", json={"password":password},
                            headers={"Origin":origin,"X-CSRF-Token":pre})
        client.headers.update({"Origin":origin,"X-CSRF-Token":login.raise_for_status().json()["csrf_token"]})
        def send(letter):
            files = {"file":("bounded.txt",letter * (8 * 1024**2),"text/plain")}
            barrier.wait()
            start = time.perf_counter()
            result = client.post("attachments/upload",files=files)
            assert result.status_code == 201
            return round((time.perf_counter()-start)*1000,1)

        # Windows virtual environments may use a launcher with a child Python process.
        script = """
        $child = Get-CimInstance Win32_Process -Filter "ParentProcessId = PIDVALUE" |
            Where-Object Name -eq 'python.exe' | Select-Object -First 1
        $server = Get-Process -Id PIDVALUE
        if ($child) { $server = Get-Process -Id $child.ProcessId }
        $server.WorkingSet64
        while ($true) {
            $server.Refresh()
            $server.WorkingSet64
            Start-Sleep -Milliseconds 10
        }
        """.replace("PIDVALUE",str(pid))
        proc = subprocess.Popen(["powershell","-NoProfile","-Command",script],stdout=subprocess.PIPE,text=True)
        try:
            baseline = int(proc.stdout.readline())
            peak = 0
            with ThreadPoolExecutor(max_workers=2) as pool:
                jobs = [pool.submit(send,letter) for letter in (b"x",b"y")]
                while not all(job.done() for job in jobs):
                    try:
                        peak = max(peak,sum(f.stat().st_size for f in (root/"staging").glob("*.part")))
                    except FileNotFoundError:
                        continue
                    time.sleep(.005)
                durations = [job.result() for job in jobs]
        finally:
            proc.terminate()
            output,_ = proc.communicate(timeout=10)
        print("resource-sample",baseline,max([baseline]+[int(v) for v in output.split()]),peak,durations)
        client.post("auth/logout").raise_for_status()
