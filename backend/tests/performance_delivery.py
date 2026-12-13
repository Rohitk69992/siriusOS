"""Explicit PDF benchmark. Run separately from the browser restart suite."""
import asyncio
from hashlib import sha256
from io import BytesIO
import secrets
from statistics import median
import time

import httpx
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
import pytest
from starlette.requests import ClientDisconnect

from app.api.v1.attachments import DocumentResponse
from app.auth.password import Argon2PasswordService
from app.auth.service import initialize_owner
from app.core.config import AppSecuritySettings
from app.domains.storage import Storage, verify
from app.main import create_app
from tests.performance_profile import resources


def pdf(size):
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    body = DecodedStreamObject()
    body.set_data(b"%" + b"p" * size + b"\n")
    page[NameObject("/Contents")] = writer._add_object(body)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.mark.anyio
async def test_delivery_cost(clean_test_db, test_settings, app_engine, app_session_factory, tmp_path):
    cfg = AppSecuritySettings(environment="test", storage_root=tmp_path / "vault")
    password = secrets.token_urlsafe(32)
    initialize_owner(app_session_factory, username="owner", display_name="Synthetic", password=password,
                     confirm_password=password, password_service=Argon2PasswordService(cfg), settings=cfg)
    app = create_app(db_settings=test_settings, security_settings=cfg, engine=app_engine)
    store = app.state.storage = Storage(cfg)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1/api/v1/") as client:
        pre = (await client.get("auth/csrf")).json()["csrf_token"]
        auth = await client.post("auth/unlock", json={"password": password}, headers={"X-CSRF-Token": pre})
        headers = {"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": auth.raise_for_status().json()["csrf_token"]}
        for size in (65536, 2**20, 8*2**20, 48*2**20):
            data = pdf(size)
            digest = sha256(data).hexdigest()
            upload = await client.post("attachments/upload", headers=headers,
                                       files={"file": ("generated.pdf", data, "application/pdf")})
            url = "attachments/" + upload.raise_for_status().json()["id"] + "/content"
            path = store.path(digest)
            sample = []
            for _ in range(6):
                start = time.perf_counter()
                with verify(path, digest, len(data)):
                    pass
                hashed = time.perf_counter()
                response = await client.get(url)
                full = time.perf_counter()
                assert response.status_code == 200 and response.content == data
                del response
                before = time.perf_counter()
                part = await client.get(url, headers={"Range":"bytes=-4096"})
                done = time.perf_counter()
                assert part.status_code == 206 and part.content == data[-4096:]
                sample.append((hashed-start, full-hashed, done-before))
            cpu = time.process_time()
            baseline = resources()
            start = time.perf_counter()
            parts = await asyncio.gather(*(client.get(url, headers={"Range":f"bytes={i}-{i+4095}"}) for i in range(4)))
            elapsed = time.perf_counter()-start
            used = resources()
            assert all(r.status_code == 206 and r.content == data[i:i+4096] for i,r in enumerate(parts))
            print("DELIVERY", len(data), *(round(median(group)*1000,2) for group in zip(*sample[1:])),
                  round(elapsed*1000,2), round((time.process_time()-cpu)*1000,2),
                  used.get("readBytes",0)-baseline.get("readBytes",0), used.get("peakRss",0))
            assert (await client.get(url, headers={"Range":"bytes=0-1,5-9"})).status_code == 416
            assert (await client.get(url, headers={"If-None-Match":part.headers["etag"]})).status_code == 304

        async def disconnected(message):
            if message["type"] == "http.response.body":
                raise OSError("Synthetic disconnect")

        store.acquire_read_slot()
        stream = verify(path, digest, len(data))
        delivery = DocumentResponse(stream, 0, len(data), store=store)
        with pytest.raises(ClientDisconnect):
            await delivery({"type":"http", "asgi":{"spec_version":"2.4"}}, None, disconnected)
        assert stream.closed
        for _ in range(cfg.storage_read_slots):
            store.acquire_read_slot(timeout=0)
        for _ in range(cfg.storage_read_slots):
            store.release_read_slot()
        with path.open("r+b") as binary:
            binary.seek(len(data)//2)
            binary.write(b"!")
        assert (await client.get(url, headers={"Range":"bytes=0-4095"})).status_code == 503
