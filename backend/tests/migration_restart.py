"""Exclusive test cluster restart after the browser migration fixture commits."""
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

import httpx


def verify_restarted_service(vault, password, docs, origin):
    backend = Path(__file__).resolve().parents[1]
    subprocess.run(["powershell", "-ExecutionPolicy", "Bypass", "-File",
                    str(backend.parent / "infrastructure/manage_local_pg.ps1"),
                    "-Mode", "test", "-Action", "restart"], capture_output=True, check=True, timeout=90)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, SIRIUSOS_USE_TEST_DB="1", SIRIUSOS_ENVIRONMENT="test",
               SIRIUSOS_STORAGE_ROOT=str(vault), SIRIUSOS_ALLOWED_ORIGINS=json.dumps([origin]))
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host",
                               "127.0.0.1", "--port", str(port), "--no-access-log"],
                              cwd=backend, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}/api/v1/", trust_env=False) as client:
            for _ in range(150):
                try:
                    if client.get("health").is_success:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.2)
            else:
                raise AssertionError("Service restart failed")
            pre = client.get("auth/csrf").json()["csrf_token"]
            response = client.post("auth/unlock", headers={"Origin": origin, "X-CSRF-Token": pre},
                                   json={"password": password})
            assert response.is_success
            note = docs["workspace.json"]["notes"][0]
            restored = client.get("notes/" + note["id"]).raise_for_status().json()
            assert restored["attachmentIds"] == note["attachmentIds"]
            for item in docs["workspace.json"]["attachments"]:
                response = client.get("attachments/" + item["id"] + "/content").raise_for_status()
                assert hashlib.sha256(response.content).hexdigest() == item["contentHash"]
    finally:
        server.terminate()
        server.wait(timeout=20)
