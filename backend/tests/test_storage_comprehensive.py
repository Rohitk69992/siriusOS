"""Comprehensive Phase 2.4 persistent file storage, security, quarantine, lifecycle, and CLI test suite."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid
import zipfile

import httpx
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, TextStringObject
import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from app.auth.password import Argon2PasswordService
from app.auth.service import initialize_owner
from app.core.config import AppSecuritySettings, DatabaseSettings
from app.database.session import transaction_scope
from app.domains import storage
from app.domains.storage import Capacity, Storage, Unavailable
from app.main import create_app
from app.models.library import (
    Attachment,
    FileObject,
    StorageQuarantineRecord,
    StorageUploadReservation,
)


async def _unlock(engine: Engine, client: httpx.AsyncClient) -> str:
    sf_mod = __import__("app.database.session", fromlist=["create_session_factory"])
    sf = sf_mod.create_session_factory(engine)
    pw = "Synthetic-Owner-Phase24-Passphrase!"
    initialize_owner(
        sf,
        username="owner",
        display_name="SiriusOS Owner",
        password=pw,
        confirm_password=pw,
        password_service=Argon2PasswordService(),
        settings=AppSecuritySettings(environment="test"),
    )
    csrf_pre = (await client.get("/api/v1/auth/csrf")).json()["csrf_token"]
    unlock = await client.post(
        "/api/v1/auth/unlock",
        json={"password": pw},
        headers={"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": csrf_pre},
    )
    assert unlock.status_code == 200
    return unlock.json()["csrf_token"]


def _build_pdf(*, pages: int = 2, js: str | None = None, launch: bool = False, password: str | None = None) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    if js is not None:
        root = writer._root_object
        js_action = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Action"),
                NameObject("/S"): NameObject("/JavaScript"),
                NameObject("/JS"): TextStringObject(js),
            }
        )
        root[NameObject("/OpenAction")] = writer._add_object(js_action)
    if launch:
        root = writer._root_object
        action = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Action"),
                NameObject("/S"): NameObject("/Launch"),
                NameObject("/F"): TextStringObject("cmd.exe"),
            }
        )
        root[NameObject("/OpenAction")] = writer._add_object(action)
    if password is not None:
        writer.encrypt(password)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _build_image(fmt: str = "PNG", size: tuple[int, int] = (32, 32)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=(20, 40, 80)).save(buf, format=fmt)
    return buf.getvalue()


def _build_zip(entries: dict[str, bytes] | None = None, *, compress: int = zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=compress) as zf:
        for name, data in (entries or {}).items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_storage_configuration_and_startup_validation(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]

    # Production without explicit storage_root fails startup; non-existent root also fails fail-closed
    prod_cfg_no_root = AppSecuritySettings(
        environment="production",
        csrf_secret_key="k8!mP#2xQ9vL4nR7tW1zY6bF3cH5jN0sD",
        trusted_hosts=["sirius.example"],
        allowed_origins=["https://sirius.example"],
        storage_root=None,
    )
    with pytest.raises(RuntimeError, match="SIRIUSOS_STORAGE_ROOT"):
        Storage(prod_cfg_no_root)

    prod_cfg_missing_dir = AppSecuritySettings(
        environment="production",
        csrf_secret_key="k8!mP#2xQ9vL4nR7tW1zY6bF3cH5jN0sD",
        trusted_hosts=["sirius.example"],
        allowed_origins=["https://sirius.example"],
        storage_root=tmp_path / "does-not-exist",
    )
    with pytest.raises(RuntimeError, match="must exist before startup"):
        Storage(prod_cfg_missing_dir)

    # Repo-local, relative, and parent-traversal paths rejected
    with pytest.raises(ValueError, match="repository"):
        AppSecuritySettings(environment="test", storage_root=repo_root / "backend" / "storage")
    with pytest.raises(ValueError, match="absolute"):
        AppSecuritySettings(environment="test", storage_root=Path("relative/vault"))
    with pytest.raises(ValueError, match="\\.\\."):
        AppSecuritySettings(environment="test", storage_staging_root=tmp_path / "a" / ".." / "b")

    # Invalid storage_types rejected
    with pytest.raises(ValueError, match="storage_types"):
        AppSecuritySettings(environment="test", storage_types="pdf,exe")
    with pytest.raises(ValueError, match="storage_types"):
        AppSecuritySettings(environment="test", storage_types="")

    # Production inequality bounds
    with pytest.raises(ValueError, match="storage_quota_bytes"):
        AppSecuritySettings(
            environment="production",
            csrf_secret_key="k8!mP#2xQ9vL4nR7tW1zY6bF3cH5jN0sD",
            trusted_hosts=["sirius.example"],
            allowed_origins=["https://sirius.example"],
            storage_quota_bytes=1024 * 1024,
            storage_max_file_bytes=2 * 1024 * 1024,
        )

    # Unidentified nonempty storage directory refused
    dirty = tmp_path / "unidentified"
    dirty.mkdir()
    (dirty / "stray.txt").write_text("data", encoding="utf-8")
    with pytest.raises(RuntimeError, match="unidentified"):
        Storage(AppSecuritySettings(environment="test", storage_root=dirty))

    # Environment mismatch refused
    dev_dir = tmp_path / "dev-vault"
    Storage(AppSecuritySettings(environment="development", storage_root=dev_dir))
    with pytest.raises(RuntimeError, match="mismatch"):
        Storage(AppSecuritySettings(environment="test", storage_root=dev_dir))

    # Separate configured staging & quarantine directories work cleanly on same filesystem
    custom_cfg = AppSecuritySettings(
        environment="test",
        storage_root=tmp_path / "main-vault",
        storage_staging_root=tmp_path / "custom-staging",
        storage_quarantine_root=tmp_path / "custom-quarantine",
    )
    st = Storage(custom_cfg)
    assert st.staging == custom_cfg.storage_staging_root
    assert st.quarantine == custom_cfg.storage_quarantine_root
    assert st.check_readiness()["ok"] is True

    # Symlink / junction rejection
    link_target = tmp_path / "link-target"
    link_target.mkdir()
    sym_root = tmp_path / "sym-vault"
    linked = False
    try:
        os.symlink(link_target, sym_root, target_is_directory=True)
        linked = True
    except OSError:
        if os.name == "nt":
            res = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(sym_root), str(link_target)],
                capture_output=True,
                text=True,
            )
            linked = res.returncode == 0
    if linked:
        with pytest.raises(RuntimeError):
            Storage(AppSecuritySettings(environment="test", storage_root=sym_root))


@pytest.mark.anyio
async def test_supported_types_pdf_quarantine_and_security_headers(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
    tmp_path: Path,
) -> None:
    sec = AppSecuritySettings(
        environment="test",
        storage_root=tmp_path / "vault",
        storage_quarantine_max_bytes=200_000,
    )
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    store = app.state.storage = Storage(sec)

    pdf_bytes = _build_pdf(pages=3)
    png_bytes = _build_image("PNG")
    jpg_bytes = _build_image("JPEG")
    md_bytes = b"# Research Notes\nUTF-8 \xcf\x80 math summary\n"

    enc_pdf = _build_pdf(pages=1, password="secret")
    js_pdf = _build_pdf(pages=1, js="app.alert('xss');")
    launch_pdf = _build_pdf(pages=1, launch=True)
    polyglot_pdf = b"<html><script>alert(1)</script></html>\n" + pdf_bytes
    fake_png = b"%PDF-1.4\nnot really a png"

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
        csrf = await _unlock(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:5173"}

        # Upload valid files across all supported formats + Unicode filename
        unicode_name = "R\u00e9sum\u00e9 \u2014 \u03b4 2026.pdf"
        r_pdf = await client.post(
            "/api/v1/attachments/upload",
            files={"file": (unicode_name, pdf_bytes, "application/pdf")},
            headers=hdrs,
        )
        assert r_pdf.status_code == 201
        pdf_meta = r_pdf.json()
        assert pdf_meta["verifiedPageCount"] == 3
        assert pdf_meta["totalPages"] == 3
        assert pdf_meta["integrityStatus"] == "verified"

        r_png = await client.post(
            "/api/v1/attachments/upload",
            files={"file": ("diagram.png", png_bytes, "image/png")},
            headers=hdrs,
        )
        r_jpg = await client.post(
            "/api/v1/attachments/upload",
            files={"file": ("photo.jpg", jpg_bytes, "image/jpeg")},
            headers=hdrs,
        )
        r_md = await client.post(
            "/api/v1/attachments/upload",
            files={"file": ("summary.md", md_bytes, "text/markdown")},
            headers=hdrs,
        )
        assert r_png.status_code == 201 and r_jpg.status_code == 201 and r_md.status_code == 201

        # Verify delivery security headers, Last-Modified, RFC 6266 UTF-8 & ASCII fallback
        inline_res = await client.get(f"/api/v1/attachments/{pdf_meta['id']}/content")
        assert inline_res.status_code == 200
        assert inline_res.content == pdf_bytes
        assert inline_res.headers["content-security-policy"] == "sandbox; default-src 'none'"
        assert inline_res.headers["x-content-type-options"] == "nosniff"
        assert "private, no-store" in inline_res.headers["cache-control"]
        assert "last-modified" in inline_res.headers
        assert inline_res.headers["content-disposition"].startswith("inline; filename=")
        assert "UTF-8''R%C3%A9sum%C3%A9" in inline_res.headers["content-disposition"]

        dl_res = await client.get(f"/api/v1/attachments/{pdf_meta['id']}/download")
        assert dl_res.status_code == 200 and dl_res.content == pdf_bytes
        assert dl_res.headers["content-disposition"].startswith("attachment; filename=")

        png_dl = await client.get(f"/api/v1/attachments/{r_png.json()['id']}/content")
        assert png_dl.headers["content-disposition"].startswith("attachment; ") and png_dl.content == png_bytes

        # Reject and quarantine active, encrypted, polyglot, and spoofed files
        bad_payloads = [
            ("encrypted.pdf", enc_pdf, "application/pdf", "encrypted_pdf_rejected"),
            ("js-action.pdf", js_pdf, "application/pdf", "active_pdf_content_rejected"),
            ("launch.pdf", launch_pdf, "application/pdf", "active_pdf_content_rejected"),
            ("polyglot.pdf", polyglot_pdf, "application/pdf", "invalid_pdf_header"),
            ("spoof.png", fake_png, "image/png", "invalid_png_magic"),
            ("binary.md", b"%PDF-1.4\nfake", "text/markdown", "invalid_text_or_polyglot"),
            ("badutf8.txt", b"\xff\xfe\xfd\x80", "text/plain", "invalid_text_or_polyglot"),
        ]
        for fname, payload, mime, expected_reason in bad_payloads:
            bad_res = await client.post(
                "/api/v1/attachments/upload",
                files={"file": (fname, payload, mime)},
                headers=hdrs,
            )
            assert bad_res.status_code == 422, f"{fname} returned {bad_res.status_code}: {bad_res.text}"

        assert not list(store.staging.iterdir())
        with transaction_scope(app.state.session_factory) as db:
            reasons = list(db.scalars(select(StorageQuarantineRecord.reason_code)).all())
            for _, _, _, expected_reason in bad_payloads:
                assert expected_reason in reasons
            assert len(list(store.quarantine.glob("*.quarantine"))) == len(bad_payloads)

        usage = (await client.get("/api/v1/attachments/storage")).json()
        assert usage["quarantinedObjects"] == len(bad_payloads)
        assert usage["quarantineBytes"] > 0

        # Quarantine quota cap: oversized invalid payload above cap is dropped safely without exceeding cap
        huge_bad = b"HTML" + (b"x" * 199_000)
        over_q = await client.post(
            "/api/v1/attachments/upload",
            files={"file": ("huge-bad.pdf", huge_bad, "application/pdf")},
            headers=hdrs,
        )
        assert over_q.status_code == 422
        assert store.usage("quarantine") <= sec.storage_quarantine_max_bytes


@pytest.mark.anyio
async def test_metadata_links_reading_progress_ranges_caching_and_restore(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sec = AppSecuritySettings(environment="test", storage_root=tmp_path / "vault")
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    store = app.state.storage = Storage(sec)

    pdf_bytes = _build_pdf(pages=4)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
        csrf = await _unlock(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:5173"}

        # Create collection, tags, note, and custom DB to verify full relational integration
        col = (await client.post("/api/v1/collections", json={"name": "AI Papers"}, headers=hdrs)).json()
        tag = (await client.post("/api/v1/tags", json={"name": "systems"}, headers=hdrs)).json()
        note = (await client.post("/api/v1/notes", json={"title": "Paper Summary"}, headers=hdrs)).json()

        up = await client.post(
            "/api/v1/attachments/upload",
            files={"file": ("paper.pdf", pdf_bytes, "application/pdf")},
            data={
                "name": "Distributed Systems Paper",
                "collectionId": col["id"],
                "tagIds": json.dumps([tag["id"]]),
            },
            headers=hdrs,
        )
        assert up.status_code == 201
        att = up.json()
        assert att["name"] == "Distributed Systems Paper"
        assert att["collectionId"] == col["id"]
        assert att["tagIds"] == [tag["id"]]
        assert att["verifiedPageCount"] == 4

        # Reject unknown multipart fields
        unk = await client.post(
            "/api/v1/attachments/upload",
            files={"file": ("p.txt", b"hello", "text/plain")},
            data={"unexpectedField": "evil"},
            headers=hdrs,
        )
        assert unk.status_code == 422

        # Link Attachment <-> Note in EntityRelation and inspect Knowledge Graph
        rel = await client.post(
            "/api/v1/graph/relations",
            json={
                "sourceType": "note",
                "sourceId": note["id"],
                "targetType": "attachment",
                "targetId": att["id"],
                "relationKind": "cites",
            },
            headers=hdrs,
        )
        assert rel.status_code == 201
        graph = (await client.get("/api/v1/graph")).json()
        assert any(e["targetId"] == att["id"] and e["sourceId"] == note["id"] for e in graph["edges"])

        # Dedicated reading-progress endpoint with strict ETag / concurrency & validation
        rp_url = f"/api/v1/attachments/{att['id']}/reading-progress"
        assert (await client.patch(rp_url, json={"lastReadPage": 2}, headers=hdrs)).status_code == 428
        assert (
            await client.patch(rp_url, json={"lastReadPage": 2}, headers={**hdrs, "If-Match": 'W/"99"'})
        ).status_code == 412
        assert (
            await client.patch(
                rp_url,
                json={"lastReadPage": 2, "expectedVersion": 99},
                headers=hdrs,
            )
        ).status_code == 409
        assert (
            await client.patch(
                rp_url,
                json={"lastReadPage": 10},
                headers={**hdrs, "If-Match": up.headers["etag"]},
            )
        ).status_code == 422

        rp_ok = await client.patch(
            rp_url,
            json={"lastReadPage": 2},
            headers={**hdrs, "If-Match": up.headers["etag"]},
        )
        assert rp_ok.status_code == 200
        rp_body = rp_ok.json()
        assert rp_body["version"] == 2
        assert rp_body["lastReadPage"] == 2
        assert rp_body["readingProgressPct"] == 50.0
        assert rp_body["lastOpenedAt"] is not None

        # Verify Last-Modified / If-Modified-Since AND full verification on every delivery path
        content_url = f"/api/v1/attachments/{att['id']}/content"
        verify_calls = 0
        orig_verify = storage.verify

        def counted_verify(*args, **kwargs):
            nonlocal verify_calls
            verify_calls += 1
            return orig_verify(*args, **kwargs)

        monkeypatch.setattr(storage, "verify", counted_verify)

        head_res = await client.head(content_url)
        assert head_res.status_code == 200 and verify_calls == 1
        range_res = await client.get(content_url, headers={"Range": "bytes=0-15"})
        assert range_res.status_code == 206 and range_res.content == pdf_bytes[:16]
        assert verify_calls == 2

        ims_res = await client.get(
            content_url,
            headers={"If-Modified-Since": head_res.headers["last-modified"]},
        )
        assert ims_res.status_code == 304

        dl_full = await client.get(f"/api/v1/attachments/{att['id']}/download")
        assert dl_full.status_code == 200 and dl_full.content == pdf_bytes
        assert verify_calls == 4

        phys = store.path(att["contentHash"])
        check_url = "/api/v1/attachments/storage/verify"
        for offset, affected_range in [(8, "bytes=0-15"), (-2, "bytes=-16")]:
            damaged = bytearray(pdf_bytes)
            damaged[offset] ^= 1
            phys.write_bytes(damaged)
            ranged, full, inspected = await asyncio.gather(
                client.get(content_url, headers={"Range": affected_range}),
                client.get(content_url),
                client.post(check_url, json={}, headers=hdrs),
            )
            assert ranged.status_code == full.status_code == 503
            assert inspected.json()["corrupted"] == 1
            assert (await client.head(content_url)).status_code == 503
            assert (await client.get(content_url, headers={"If-None-Match": head_res.headers["etag"]})).status_code == 503
            assert (await client.get(content_url, headers={"Range": "bytes=999999999-"})).status_code == 503
            assert phys.read_bytes() == damaged
            assert (await client.get(f"/api/v1/attachments/{att['id']}")).json()["id"] == att["id"]
        phys.write_bytes(pdf_bytes)
        assert (await client.post(check_url, json={}, headers=hdrs)).json()["verified"] == 1

        # Trash attachment & parent collection -> restore detaches trashed collectionId
        col_get = await client.get(f"/api/v1/collections/{col['id']}")
        assert (
            await client.delete(
                f"/api/v1/attachments/{att['id']}",
                headers={**hdrs, "If-Match": rp_ok.headers["etag"]},
            )
        ).status_code == 200
        assert (
            await client.delete(
                f"/api/v1/collections/{col['id']}",
                headers={**hdrs, "If-Match": col_get.headers["etag"]},
            )
        ).status_code == 200

        restored = await client.post(
            f"/api/v1/trash/attachment/{att['id']}/restore",
            headers={**hdrs, "If-Match": 'W/"3"'},
        )
        assert restored.status_code == 200
        assert "collectionId" in restored.json()["adjustedFields"]
        assert (await client.get(f"/api/v1/attachments/{att['id']}")).json()["collectionId"] is None

        # Restore refuses when physical binary is missing or corrupted
        meta_now = await client.get(f"/api/v1/attachments/{att['id']}")
        del_again = await client.delete(
            f"/api/v1/attachments/{att['id']}",
            headers={**hdrs, "If-Match": meta_now.headers["etag"]},
        )
        assert del_again.status_code == 200

        phys = store.path(att["contentHash"])
        phys.unlink()
        blocked_restore = await client.post(
            f"/api/v1/trash/attachment/{att['id']}/restore",
            headers={**hdrs, "If-Match": del_again.headers["etag"]},
        )
        assert blocked_restore.status_code == 503
        with transaction_scope(app.state.session_factory) as db:
            fo = db.get(FileObject, uuid.UUID(att["fileObjectId"]))
            assert fo is not None and fo.upload_status == "missing" and fo.integrity_status == "missing"


@pytest.mark.anyio
async def test_storage_metrics_verify_endpoint_pending_deletion_and_cli(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vault = tmp_path / "vault"
    sec = AppSecuritySettings(
        environment="test",
        storage_root=vault,
        storage_staging_max_bytes=4096,
        storage_reservation_ttl_seconds=60,
    )
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    store = app.state.storage = Storage(sec)

    sample = b"SiriusOS-Phase24-Integrity-Bytes" * 40
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
        csrf = await _unlock(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:5173"}

        a = (
            await client.post(
                "/api/v1/attachments/upload",
                files={"file": ("copy1.txt", sample, "text/plain")},
                headers=hdrs,
            )
        ).json()
        b = (
            await client.post(
                "/api/v1/attachments/upload",
                files={"file": ("copy2.txt", sample, "text/plain")},
                headers=hdrs,
            )
        ).json()
        assert a["fileObjectId"] == b["fileObjectId"]

        usage = (await client.get("/api/v1/attachments/storage")).json()
        assert usage["activeAttachments"] == 2
        assert usage["physicalObjects"] == 1
        assert usage["physicalBytes"] == len(sample)
        assert usage["logicalBytes"] == 2 * len(sample)
        assert usage["deduplicationSavingsBytes"] == len(sample)
        assert usage["reservedBytes"] == 0
        assert usage["diskFreeBytes"] > 0 and usage["diskTotalBytes"] >= usage["diskFreeBytes"]

        # Staging reservation concurrency guard
        res_id, _ = store.acquire_upload_reservation(
            app.state.session_factory,
            declared_bytes=3000,
            staging_key="staging/res1.part",
        )
        try:
            with pytest.raises(Capacity):
                store.acquire_upload_reservation(
                    app.state.session_factory,
                    declared_bytes=2000,
                    staging_key="staging/res2.part",
                )
        finally:
            store.release_upload_reservation(app.state.session_factory, res_id)

        # Health degrades cleanly without leaking path when marker breaks
        marker = vault / ".siriusos-v1"
        marker.unlink()
        h_bad = await client.get("/api/v1/health")
        assert h_bad.status_code == 503
        assert h_bad.json()["storage"] == "unavailable"
        assert str(vault) not in h_bad.text
        marker.write_text("test", encoding="ascii")
        assert (await client.get("/api/v1/health")).status_code == 200

        # Verify integrity endpoint detects healthy & corrupted objects cleanly
        v_ok = (await client.post("/api/v1/attachments/storage/verify", json={}, headers=hdrs)).json()
        assert v_ok["checked"] == 1 and v_ok["verified"] == 1 and v_ok["corrupted"] == 0

        phys = store.path(a["contentHash"])
        phys.write_bytes(b"Z" * len(sample))
        v_bad = (await client.post("/api/v1/attachments/storage/verify", json={}, headers=hdrs)).json()
        assert v_bad["corrupted"] == 1
        assert (await client.get("/api/v1/attachments/storage")).json()["corruptedObjects"] == 1

        # Restore valid bytes -> verify resets to healthy
        phys.write_bytes(sample)
        assert (await client.post("/api/v1/attachments/storage/verify", json={}, headers=hdrs)).json()["verified"] == 1

        # Soft delete + purge a -> physical binary kept; soft delete + purge b with unlink failure -> pending_deletion
        del_a = await client.delete(
            f"/api/v1/attachments/{a['id']}",
            headers={**hdrs, "If-Match": f'W/"{a["version"]}"'},
        )
        assert (
            await client.delete(
                f"/api/v1/trash/attachment/{a['id']}",
                headers={**hdrs, "If-Match": del_a.headers["etag"]},
            )
        ).status_code == 200
        assert phys.exists()

        del_b = await client.delete(
            f"/api/v1/attachments/{b['id']}",
            headers={**hdrs, "If-Match": f'W/"{b["version"]}"'},
        )
        with monkeypatch.context() as m:
            orig_unlink = Path.unlink

            def deny_obj_unlink(self_path: Path, *args, **kwargs):
                if self_path == phys:
                    raise PermissionError("simulated open reader handle")
                return orig_unlink(self_path, *args, **kwargs)

            m.setattr(Path, "unlink", deny_obj_unlink)
            purge_b = await client.delete(
                f"/api/v1/trash/attachment/{b['id']}",
                headers={**hdrs, "If-Match": del_b.headers["etag"]},
            )
            assert purge_b.status_code == 200

        # Physical object stays safely tracked in pending_deletion until retried
        assert phys.exists()
        assert (await client.get("/api/v1/attachments/storage")).json()["pendingDeletionObjects"] == 1

    # CLI verification & retry-deletions dry-run vs apply
    backend_dir = Path(__file__).resolve().parents[1]
    cli_env = dict(
        os.environ,
        SIRIUSOS_USE_TEST_DB="1",
        SIRIUSOS_ENVIRONMENT="test",
        SIRIUSOS_STORAGE_ROOT=str(vault),
    )

    def run_cli(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "app.cli", "storage", *args],
            cwd=backend_dir,
            env=cli_env,
            capture_output=True,
            text=True,
            check=check,
        )

    assert json.loads(run_cli("config", "--target", "test").stdout)["environment"] == "test"
    assert json.loads(run_cli("readiness", "--target", "test").stdout)["ok"] is True
    assert json.loads(run_cli("usage", "--target", "test").stdout)["pendingDeletionObjects"] == 1

    dry = json.loads(run_cli("retry-deletions", "--target", "test").stdout)
    assert dry["pendingDeletions"] == 1 and dry["removed"] == 0 and phys.exists()

    applied = json.loads(run_cli("retry-deletions", "--target", "test", "--apply").stdout)
    assert applied["removed"] == 1 and not phys.exists()

    mismatch = run_cli("readiness", "--target", "dev", check=False)
    assert mismatch.returncode != 0


@pytest.mark.anyio
async def test_zip_attachment_validation_quarantine_dedupe_limits_and_download(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
    tmp_path: Path,
) -> None:
    sec = AppSecuritySettings(
        environment="test",
        storage_root=tmp_path / "vault-zip",
        storage_max_file_bytes=4096,
        storage_quarantine_max_bytes=200_000,
    )
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    store = app.state.storage = Storage(sec)

    valid_zip = _build_zip({"nested/secret-doc.txt": b"Synthetic zip content\n", "nested/inner.html": b"<script>alert(1)</script>"})
    empty_zip = _build_zip({})
    other_zip = _build_zip({"dataset.csv": b"a,b\n1,2\n"})

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
        csrf = await _unlock(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:5173"}

        # Valid application/zip upload
        up_std = await client.post(
            "/api/v1/attachments/upload",
            files={"file": ("archive-one.zip", valid_zip, "application/zip")},
            headers=hdrs,
        )
        assert up_std.status_code == 201
        std_meta = up_std.json()
        assert std_meta["fileKind"] == "other"
        assert std_meta["mimeType"] == "application/zip"
        assert std_meta["integrityStatus"] == "verified"

        # Valid application/x-zip-compressed upload preserves MIME and deduplicates identical bytes cleanly
        up_win = await client.post(
            "/api/v1/attachments/upload",
            files={"file": ("archive-dup.zip", valid_zip, "application/x-zip-compressed")},
            headers=hdrs,
        )
        assert up_win.status_code == 201
        assert up_win.json()["fileObjectId"] == std_meta["fileObjectId"]

        # Valid distinct Windows MIME ZIP preserves application/x-zip-compressed on FileObject & Attachment
        up_distinct = await client.post(
            "/api/v1/attachments/upload",
            files={"file": ("windows-bundle.zip", other_zip, "application/x-zip-compressed")},
            headers=hdrs,
        )
        assert up_distinct.status_code == 201
        distinct_meta = up_distinct.json()
        assert distinct_meta["fileKind"] == "other"
        assert distinct_meta["mimeType"] == "application/x-zip-compressed"

        # Empty 22-byte EOCD ZIP with generic MIME falls back cleanly to application/zip
        up_empty = await client.post(
            "/api/v1/attachments/upload",
            files={"file": ("empty-eocd.zip", empty_zip, "application/octet-stream")},
            headers=hdrs,
        )
        assert up_empty.status_code == 201
        assert up_empty.json()["mimeType"] == "application/zip"

        # Verify opaque attachment download headers and exact bytes (never inline, never extracted)
        for endpoint in ("content", "download"):
            res = await client.get(f"/api/v1/attachments/{distinct_meta['id']}/{endpoint}")
            assert res.status_code == 200
            assert res.content == other_zip
            assert res.headers["content-type"].startswith("application/x-zip-compressed")
            assert res.headers["content-disposition"].startswith("attachment; filename=")
            assert res.headers["x-content-type-options"] == "nosniff"
            assert res.headers["content-security-policy"] == "sandbox; default-src 'none'"
            assert "private, no-store" in res.headers["cache-control"]

        rng = await client.get(
            f"/api/v1/attachments/{std_meta['id']}/download",
            headers={"Range": "bytes=0-15"},
        )
        assert rng.status_code == 206 and rng.content == valid_zip[:16]

        # Confirm archive entry paths were never extracted into private storage
        on_disk = {p.name for p in store.root.rglob("*")}
        assert "secret-doc.txt" not in on_disk and "inner.html" not in on_disk and "dataset.csv" not in on_disk

        # Reject and quarantine malformed, truncated, fake, and polyglot ZIP payloads
        eocd_pos = valid_zip.rfind(b"PK\x05\x06")
        tampered_offset = bytearray(valid_zip)
        cd_pos = tampered_offset.find(b"PK\x01\x02")
        # Corrupt central directory local header offset out of bounds
        tampered_offset[cd_pos + 42 : cd_pos + 46] = b"\xff\xff\x00\x00"
        malformed_cases = [
            ("text-as-zip.zip", b"not-a-zip-archive-at-all", "application/zip", "invalid_zip"),
            ("short.zip", b"PK\x03\x04short", "application/zip", "invalid_zip"),
            ("truncated.zip", valid_zip[:eocd_pos], "application/x-zip-compressed", "invalid_zip"),
            ("png-as-zip.zip", _build_image("PNG"), "application/zip", "invalid_zip"),
            ("polyglot.zip", b"<html><script>alert(1)</script></html>" + valid_zip, "application/zip", "invalid_zip"),
            ("bad-cd-offset.zip", bytes(tampered_offset), "application/zip", "invalid_zip"),
            ("zip-as-txt.txt", valid_zip, "text/plain", "invalid_text_or_polyglot"),
            ("empty-zip-as-md.md", empty_zip, "text/markdown", "invalid_text_or_polyglot"),
        ]
        for fname, payload, mime, reason in malformed_cases:
            bad = await client.post(
                "/api/v1/attachments/upload",
                files={"file": (fname, payload, mime)},
                headers=hdrs,
            )
            assert bad.status_code == 422, f"{fname} returned {bad.status_code}: {bad.text}"

        with transaction_scope(app.state.session_factory) as db:
            reasons = list(db.scalars(select(StorageQuarantineRecord.reason_code)).all())
            assert reasons.count("invalid_zip") == 6
            assert reasons.count("invalid_text_or_polyglot") == 2

        # Unsupported extension or conflicting MIME rejected cleanly with 415
        bad_exe = await client.post(
            "/api/v1/attachments/upload",
            files={"file": ("installer.exe", valid_zip, "application/zip")},
            headers=hdrs,
        )
        assert bad_exe.status_code == 415
        bad_mime = await client.post(
            "/api/v1/attachments/upload",
            files={"file": ("fake.zip", valid_zip, "application/pdf")},
            headers=hdrs,
        )
        assert bad_mime.status_code == 415

        # Oversized synthetic ZIP rejected cleanly with 413 without creating FileObject
        oversized_zip = _build_zip({"big.bin": b"Z" * 8000}, compress=zipfile.ZIP_STORED)
        assert len(oversized_zip) > sec.storage_max_file_bytes
        too_large = await client.post(
            "/api/v1/attachments/upload",
            files={"file": ("huge.zip", oversized_zip, "application/zip")},
            headers=hdrs,
        )
        assert too_large.status_code == 413

        # Logout enforces 401 on attachment download & content routes
        await client.post("/api/v1/auth/logout", headers=hdrs)
        assert (await client.get(f"/api/v1/attachments/{std_meta['id']}/download")).status_code == 401
        assert (await client.get(f"/api/v1/attachments/{std_meta['id']}/content")).status_code == 401
