"""Phase 2.7 backup capture, integrity verification, failure injection, and secondary-copy tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import uuid

import httpx
from pypdf import PdfWriter
import pytest
from sqlalchemy import Engine, select, text

from app.auth.password import Argon2PasswordService
from app.auth.service import initialize_owner
from app.core.config import AppSecuritySettings, DatabaseSettings
from app.database.session import create_session_factory
from app.domains.backup.catalog import (
    load_catalog,
    rebuild_catalog,
    reconcile_interrupted_staging,
    set_backup_pinned,
)
from app.domains.backup.crypto import generate_key_file, key_spec_from_passphrase, load_key_from_file
from app.domains.backup.destinations import init_backup_destination
from app.domains.backup.engine import create_backup, transfer_to_secondary, verify_backup_set
from app.domains.backup.exceptions import (
    BackupCompatibilityError,
    BackupCryptoError,
    BackupDatabaseError,
    BackupError,
    BackupIntegrityError,
)
from app.domains.storage import Storage
from app.main import create_app


def _build_pdf(pages: int = 2, tag_byte: bytes = b"A") -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    writer.add_metadata({"/Subject": f"SiriusOS Synthetic {tag_byte.decode('ascii', errors='ignore')}"})
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


async def seed_rich_synthetic_workspace(
    app_engine: Engine,
    test_settings: DatabaseSettings,
    vault_root: Path,
    owner_password: str,
    environment: str = "test",
) -> dict[str, object]:
    """Populate representative records across all SiriusOS domains including deduplicated and trashed PDFs."""
    sec = AppSecuritySettings(environment=environment, storage_root=vault_root)
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    app.state.storage = Storage(sec)

    sf = create_session_factory(app_engine)
    initialize_owner(
        sf,
        username="owner",
        display_name="Synthetic Owner",
        password=owner_password,
        confirm_password=owner_password,
        password_service=Argon2PasswordService(),
        settings=sec,
    )

    pdf_a = _build_pdf(pages=3, tag_byte=b"ALPHA")
    pdf_b = _build_pdf(pages=1, tag_byte=b"TRASH")
    md_bytes = b"# Quantum Notes\n$$\n\\nabla_{\\theta} \\mathcal{L}(\\theta) = 0\n$$\n"

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
        csrf_pre = (await client.get("/api/v1/auth/csrf")).json()["csrf_token"]
        unlock = await client.post(
            "/api/v1/auth/unlock",
            json={"password": owner_password},
            headers={"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": csrf_pre},
        )
        assert unlock.status_code == 200
        session_cookie = unlock.cookies.get(sec.resolved_session_cookie_name)
        csrf = unlock.json()["csrf_token"]
        hdrs = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:5173"}

        # Collection + Tag + Resource + Inbox
        parent_col = (await client.post("/api/v1/collections", json={"name": "Root Systems"}, headers=hdrs)).json()
        child_col = (
            await client.post(
                "/api/v1/collections",
                json={"name": "Distributed Storage", "parentId": parent_col["id"]},
                headers=hdrs,
            )
        ).json()
        tag = (await client.post("/api/v1/tags", json={"name": "architecture"}, headers=hdrs)).json()
        res = (
            await client.post(
                "/api/v1/resources",
                json={
                    "title": "PostgreSQL MVCC Internals",
                    "url": "https://example.org/pg-mvcc",
                    "collectionId": child_col["id"],
                    "tagIds": [tag["id"]],
                },
                headers=hdrs,
            )
        ).json()
        inbox = (
            await client.post(
                "/api/v1/inbox",
                json={"kind": "note", "title": "DR Drill Checklist", "content": "Verify offline keys"},
                headers=hdrs,
            )
        ).json()

        # Notes with math markup, revision, and wiki-link
        math_html = (
            '<p>Derivative <span data-type="inline-math" '
            'data-latex="f\'(x) = \\lim_{h\\to 0} \\frac{f(x+h)-f(x)}{h}"></span></p>'
        )
        note1 = (
            await client.post(
                "/api/v1/notes",
                json={
                    "title": "Backup Consistency Proofs",
                    "contentHtml": math_html,
                    "collectionId": child_col["id"],
                    "tagIds": [tag["id"]],
                },
                headers=hdrs,
            )
        ).json()
        note1_upd_resp = await client.patch(
            f"/api/v1/notes/{note1['id']}",
            json={"title": "Backup Consistency Proofs v2", "recordRevision": True, "revisionSummary": "v2"},
            headers={**hdrs, "If-Match": f'"{note1["version"]}"'},
        )
        assert note1_upd_resp.status_code == 200
        note1_upd = note1_upd_resp.json()
        note2 = (
            await client.post(
                "/api/v1/notes",
                json={
                    "title": "Recovery Checklist",
                    "contentHtml": "<p>Restore isolated database first.</p>",
                    "parentId": note1["id"],
                    "linkedNoteIds": [note1["id"]],
                },
                headers=hdrs,
            )
        ).json()

        # Attachments: 2 logical entries sharing 1 physical PDF + 1 markdown + 1 trashed PDF
        att1 = (
            await client.post(
                "/api/v1/attachments/upload",
                files={"file": ("consistency.pdf", pdf_a, "application/pdf")},
                data={"name": "Consistency Paper Primary", "collectionId": child_col["id"]},
                headers=hdrs,
            )
        ).json()
        att2_dup = (
            await client.post(
                "/api/v1/attachments/upload",
                files={"file": ("consistency-copy.pdf", pdf_a, "application/pdf")},
                data={"name": "Consistency Paper Duplicate Ref"},
                headers=hdrs,
            )
        ).json()
        assert att1["fileObjectId"] == att2_dup["fileObjectId"]
        att_md = (
            await client.post(
                "/api/v1/attachments/upload",
                files={"file": ("formulas.md", md_bytes, "text/markdown")},
                headers=hdrs,
            )
        ).json()
        att_trash = (
            await client.post(
                "/api/v1/attachments/upload",
                files={"file": ("old-draft.pdf", pdf_b, "application/pdf")},
                headers=hdrs,
            )
        ).json()
        assert (
            await client.delete(
                f"/api/v1/attachments/{att_trash['id']}",
                headers={**hdrs, "If-Match": f'"{att_trash["version"]}"'},
            )
        ).status_code == 200

        # Project, Task + Dependency, Learning Track, Goal, Calendar, Focus, Custom Database, Graph, Preferences
        proj = (
            await client.post(
                "/api/v1/projects",
                json={"name": "SiriusOS Durability", "category": "software", "status": "active"},
                headers=hdrs,
            )
        ).json()
        task1 = (
            await client.post(
                "/api/v1/tasks",
                json={"title": "Take Baseline Backup", "projectId": proj["id"], "priority": "high"},
                headers=hdrs,
            )
        ).json()
        task2 = (
            await client.post(
                "/api/v1/tasks",
                json={
                    "title": "Verify Restore Target",
                    "projectId": proj["id"],
                    "dependencyIds": [task1["id"]],
                },
                headers=hdrs,
            )
        ).json()
        track = (
            await client.post(
                "/api/v1/learning/tracks",
                json={
                    "name": "PostgreSQL Reliability",
                    "modules": [{"title": "MVCC & Snapshots", "topics": [{"title": "Repeatable Read"}]}],
                },
                headers=hdrs,
            )
        ).json()
        goal = (
            await client.post(
                "/api/v1/goals",
                json={"title": "Zero Data Loss", "horizon": "yearly", "projectIds": [proj["id"]], "trackIds": [track["id"]]},
                headers=hdrs,
            )
        ).json()
        await client.post(
            "/api/v1/calendar/events",
            json={"title": "Monthly DR Drill", "date": "2026-12-20", "allDay": True, "category": "academic"},
            headers=hdrs,
        )
        now_dt = datetime.now(timezone.utc)
        await client.post(
            "/api/v1/focus/sessions",
            json={
                "title": "DR Engineering",
                "focusDurationMinutes": 25,
                "breakDurationMinutes": 5,
                "startedAt": (now_dt - timedelta(minutes=25)).isoformat(),
                "endedAt": now_dt.isoformat(),
                "elapsedSeconds": 1500,
                "status": "completed",
                "taskId": task1["id"],
            },
            headers=hdrs,
        )

        # Custom database with typed properties & values
        cdb = (
            await client.post(
                "/api/v1/databases",
                json={
                    "name": "Recovery Drills",
                    "properties": [
                        {"id": "p_notes", "name": "Summary", "type": "text"},
                        {"id": "p_rto", "name": "RTO Min", "type": "number"},
                        {"id": "p_ok", "name": "Verified", "type": "checkbox"},
                        {"id": "p_ref", "name": "Linked Note", "type": "relation", "relationTarget": "notes"},
                        {"id": "p_file", "name": "Report PDF", "type": "file"},
                    ],
                },
                headers=hdrs,
            )
        ).json()
        await client.post(
            f"/api/v1/databases/{cdb['id']}/records",
            json={
                "values": {
                    "p_notes": "Encrypted AES-GCM test",
                    "p_rto": 1.5,
                    "p_ok": True,
                    "p_ref": note1["id"],
                    "p_file": att1["id"],
                }
            },
            headers=hdrs,
        )
        await client.post(
            "/api/v1/graph/relations",
            json={
                "sourceType": "note",
                "sourceId": note1["id"],
                "targetType": "attachment",
                "targetId": att1["id"],
                "relationKind": "attached_file",
            },
            headers=hdrs,
        )
        await client.patch(
            "/api/v1/preferences",
            json={"ownerName": "Synthetic Owner", "timezone": "Asia/Kolkata"},
            headers={**hdrs, "If-Match": '"1"'},
        )
        await client.post(
            "/api/v1/pinned-items",
            json={"entityType": "note", "entityId": note1["id"]},
            headers=hdrs,
        )

    return {
        "sessionCookie": session_cookie,
        "noteId": note1["id"],
        "noteMathHtml": note1_upd["contentHtml"],
        "note2Id": note2["id"],
        "att1Id": att1["id"],
        "att1Sha": att1["contentHash"],
        "att2DupId": att2_dup["id"],
        "attMdId": att_md["id"],
        "attTrashId": att_trash["id"],
        "customDbId": cdb["id"],
        "task1Id": task1["id"],
        "task2Id": task2["id"],
        "resourceId": res["id"],
        "inboxId": inbox["id"],
        "goalId": goal["id"],
        "pdfABytes": pdf_a,
        "pdfBBytes": pdf_b,
    }


@pytest.mark.anyio
async def test_encrypted_backup_verify_secondary_transfer_and_catalog_rebuild(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
    tmp_path: Path,
) -> None:
    vault = tmp_path / "vault"
    owner_pw = "Synthetic-Owner-DR-Test-2026!"
    seeded = await seed_rich_synthetic_workspace(app_engine, test_settings, vault, owner_pw)

    sec = AppSecuritySettings(environment="test", storage_root=vault)
    store = Storage(sec)
    db_target = test_settings.resolve_target(use_app_role=False, use_test_db=True)

    primary = init_backup_destination(tmp_path / "bk-primary", role="primary", environment="test", cfg=sec)
    secondary = init_backup_destination(tmp_path / "bk-secondary", role="secondary", environment="test", cfg=sec)

    key_path = tmp_path / "keys" / "backup.bkey"
    generate_key_file(key_path)
    key_spec = load_key_from_file(key_path)

    res = create_backup(
        db_target=db_target,
        store=store,
        dest=primary,
        sec_cfg=sec,
        key_spec=key_spec,
        require_encryption=True,
        backup_type="pre_upgrade",
        pinned=True,
        note="Synthetic encrypted backup verification",
    )
    bid = res["backupId"]
    assert res["encrypted"] is True
    assert res["pinned"] is True
    assert res["counts"]["tableCount"] == 57
    assert res["counts"]["uniqueObjects"] == 3  # att1 & att2_dup share 1 + md + trashed pdf
    assert res["counts"]["logicalAttachments"] == 4

    bdir = primary.backups_dir / bid
    # Confidentiality check: sensitive workspace strings and owner hash must NOT leak in unencrypted envelope.json
    env_text = (bdir / "envelope.json").read_text(encoding="utf-8")
    assert "Backup Consistency Proofs" not in env_text
    assert "Quantum Notes" not in env_text
    assert "$argon2" not in env_text
    assert (bdir / "manifest.senc").is_file()
    assert not (bdir / "manifest.json").exists()

    # Standalone verification succeeds with right key
    ver = verify_backup_set(bdir, key_spec=key_spec)
    assert ver["ok"] is True and ver["verifiedObjects"] == 3

    # Secondary transfer requires encryption by default & verifies target files
    tr = transfer_to_secondary(
        backup_id=bid,
        primary=primary,
        secondary=secondary,
        key_spec=key_spec,
        require_encrypted=True,
    )
    assert tr["status"] == "transferred_and_verified"
    assert verify_backup_set(secondary.backups_dir / bid, key_spec=key_spec)["ok"] is True

    # Catalog survival: delete backup-catalog.json completely and rebuild from disk without DB
    cat_file = primary.catalog_dir / "backup-catalog.json"
    cat_file.unlink()
    rebuilt = rebuild_catalog(primary)
    assert len(rebuilt["backups"]) == 1
    assert rebuilt["backups"][0]["backupId"] == bid
    assert rebuilt["backups"][0]["pinned"] is True


@pytest.mark.anyio
async def test_backup_integrity_tampering_and_failure_injection(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
    tmp_path: Path,
) -> None:
    vault = tmp_path / "vault"
    owner_pw = "Synthetic-Owner-Failure-Inj-2026!"
    seeded = await seed_rich_synthetic_workspace(app_engine, test_settings, vault, owner_pw)

    sec = AppSecuritySettings(environment="test", storage_root=vault)
    store = Storage(sec)
    db_target = test_settings.resolve_target(use_app_role=False, use_test_db=True)
    primary = init_backup_destination(tmp_path / "bk-primary", role="primary", environment="test", cfg=sec)
    secondary = init_backup_destination(tmp_path / "bk-secondary", role="secondary", environment="test", cfg=sec)

    key_path = tmp_path / "keys" / "backup.bkey"
    generate_key_file(key_path)
    key_spec = load_key_from_file(key_path)
    wrong_key_path = tmp_path / "keys" / "wrong.bkey"
    generate_key_file(wrong_key_path)
    wrong_key = load_key_from_file(wrong_key_path)

    # Create valid baseline backup (encrypted + one unencrypted for plaintext tampering matrix)
    enc_res = create_backup(
        db_target=db_target,
        store=store,
        dest=primary,
        sec_cfg=sec,
        key_spec=key_spec,
        require_encryption=True,
    )
    plain_res = create_backup(
        db_target=db_target,
        store=store,
        dest=primary,
        sec_cfg=sec,
        key_spec=None,
        require_encryption=False,
    )
    enc_bid = enc_res["backupId"]
    plain_bid = plain_res["backupId"]

    # Unencrypted backup cannot transfer to secondary when encryption is required
    with pytest.raises(BackupCryptoError, match="unencrypted"):
        transfer_to_secondary(
            backup_id=plain_bid,
            primary=primary,
            secondary=secondary,
            require_encrypted=True,
        )

    # 1. Interruption at every lifecycle stage quarantines staging & preserves previous valid backups
    for stage in ("after_created", "before_pg_dump", "after_pg_dump", "after_object", "before_encrypt_dump", "before_manifest"):
        def _boom(s: str, target_stage: str = stage) -> None:
            if s == target_stage:
                raise RuntimeError(f"Injected interruption at {target_stage}")

        with pytest.raises(RuntimeError, match="Injected interruption"):
            create_backup(
                db_target=db_target,
                store=store,
                dest=primary,
                sec_cfg=sec,
                key_spec=key_spec,
                test_fault_hook=_boom,
            )
        assert not any(primary.staging_dir.iterdir())
        assert (primary.backups_dir / enc_bid).is_dir()
        assert (primary.backups_dir / plain_bid).is_dir()

    # 2. Simulated mid-staging crash directory detected and quarantined
    crashed = primary.staging_dir / "bkp-20261213T000000Z-crashed"
    crashed.mkdir()
    (crashed / "state.json").write_text(json.dumps({"backupId": "bkp-crashed", "state": "capturing_objects"}), encoding="utf-8")
    interrupted = reconcile_interrupted_staging(primary)
    assert interrupted == ["bkp-crashed"]
    assert not crashed.exists()
    assert any("interrupted-" in p.name for p in primary.quarantine_dir.iterdir())

    # 3. Database unavailable fails cleanly and preserves existing valid backups
    bad_db = db_target.__class__(
        host="127.0.0.1",
        port=59999,
        database="missing_db",
        user=db_target.user,
        password=db_target.password,
        role_kind="test-migrator",
    )
    with pytest.raises(BackupDatabaseError):
        create_backup(db_target=bad_db, store=store, dest=primary, sec_cfg=sec, key_spec=key_spec)
    assert verify_backup_set(primary.backups_dir / enc_bid, key_spec=key_spec)["ok"] is True

    # 4. Same-size corruption in source physical vault blocks new backup completion!
    phys_obj = store.path(str(seeded["att1Sha"]))
    orig_bytes = phys_obj.read_bytes()
    corrupted_bytes = bytearray(orig_bytes)
    corrupted_bytes[10] ^= 0xFF
    phys_obj.write_bytes(corrupted_bytes)
    try:
        with pytest.raises(BackupIntegrityError, match="missing or corrupted"):
            create_backup(db_target=db_target, store=store, dest=primary, sec_cfg=sec, key_spec=key_spec)
    finally:
        phys_obj.write_bytes(orig_bytes)

    # 5. Missing source physical file blocks new backup completion!
    phys_obj.unlink()
    try:
        with pytest.raises(BackupIntegrityError, match="Missing physical vault object"):
            create_backup(db_target=db_target, store=store, dest=primary, sec_cfg=sec, key_spec=key_spec)
    finally:
        phys_obj.write_bytes(orig_bytes)

    # 6. Tampering detection matrix on copied backup sets (preserving originals)
    # 6a. Wrong decryption key
    with pytest.raises(BackupCryptoError):
        verify_backup_set(primary.backups_dir / enc_bid, key_spec=wrong_key)

    # 6b. Truncated encrypted dump
    copy_enc = tmp_path / "tamper-enc"
    shutil.copytree(primary.backups_dir / enc_bid, copy_enc)
    enc_dump = copy_enc / "database" / "workspace.dump.senc"
    enc_dump.write_bytes(enc_dump.read_bytes()[:-32])
    with pytest.raises(BackupError):
        verify_backup_set(copy_enc, key_spec=key_spec)

    # 6c. Unsupported formatVersion
    copy_ver = tmp_path / "tamper-ver"
    shutil.copytree(primary.backups_dir / enc_bid, copy_ver)
    env_doc = json.loads((copy_ver / "envelope.json").read_text(encoding="utf-8"))
    env_doc["formatVersion"] = 999
    (copy_ver / "envelope.json").write_text(json.dumps(env_doc), encoding="utf-8")
    with pytest.raises(BackupCompatibilityError):
        verify_backup_set(copy_ver, key_spec=key_spec)

    # 6d. Unexpected untracked entry inside backup directory
    copy_extra = tmp_path / "tamper-extra"
    shutil.copytree(primary.backups_dir / enc_bid, copy_extra)
    (copy_extra / "rogue.txt").write_text("unexpected", encoding="utf-8")
    with pytest.raises(BackupIntegrityError, match="Unexpected untracked"):
        verify_backup_set(copy_extra, key_spec=key_spec)

    # 6e. Plaintext tampering cases: missing dump, corrupted dump, missing object, same-size object corruption, modified manifest
    for kind in ("missing_dump", "corrupt_dump", "missing_obj", "same_size_obj", "mod_manifest"):
        tdir = tmp_path / f"plain-{kind}"
        shutil.copytree(primary.backups_dir / plain_bid, tdir)
        if kind == "missing_dump":
            (tdir / "database" / "workspace.dump").unlink()
        elif kind == "corrupt_dump":
            (tdir / "database" / "workspace.dump").write_bytes(b"corrupted-not-pg-dump")
        elif kind == "missing_obj":
            sha = str(seeded["att1Sha"])
            (tdir / "objects" / sha[:2] / sha[2:4] / sha).unlink()
        elif kind == "same_size_obj":
            sha = str(seeded["att1Sha"])
            p = tdir / "objects" / sha[:2] / sha[2:4] / sha
            b = bytearray(p.read_bytes())
            b[len(b) // 2] ^= 0x55
            p.write_bytes(b)
        elif kind == "mod_manifest":
            mpath = tdir / "manifest.json"
            mdoc = json.loads(mpath.read_text(encoding="utf-8"))
            mdoc["note"] = "tampered"
            mpath.write_text(json.dumps(mdoc), encoding="utf-8")
        with pytest.raises(BackupIntegrityError):
            verify_backup_set(tdir, key_spec=None)

    # 6f. Unsafe symlink inside backup dir
    copy_sym = tmp_path / "tamper-sym"
    shutil.copytree(primary.backups_dir / enc_bid, copy_sym)
    sym_target = tmp_path / "outside.txt"
    sym_target.write_text("outside", encoding="utf-8")
    try:
        os.symlink(sym_target, copy_sym / "evil-link")
    except OSError:
        # Windows non-admin directory junction fallback
        res = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(copy_sym / "evil-link"), str(tmp_path)],
            capture_output=True,
        )
        if res.returncode == 0:
            with pytest.raises(Exception):
                verify_backup_set(copy_sym, key_spec=key_spec)
    else:
        with pytest.raises(Exception):
            verify_backup_set(copy_sym, key_spec=key_spec)

    # 7. Passphrase-encrypted backup verification
    pass_res = create_backup(
        db_target=db_target,
        store=store,
        dest=primary,
        sec_cfg=sec,
        key_spec=key_spec_from_passphrase("synthetic-passphrase-backup-2026!"),
        require_encryption=True,
        backup_type="pre_migration",
    )
    assert verify_backup_set(
        primary.backups_dir / pass_res["backupId"],
        key_spec=key_spec_from_passphrase("synthetic-passphrase-backup-2026!"),
    )["ok"] is True
