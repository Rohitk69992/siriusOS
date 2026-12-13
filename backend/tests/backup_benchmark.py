"""Isolated Phase 2.7 backup and restoration benchmark harness.

Measures small and medium synthetic workloads (structured records + deduplicated binaries)
without touching development (5435) or writing artifacts inside the Git repository.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
import time
import tracemalloc
import uuid

from argon2 import PasswordHasher
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from sqlalchemy import text

_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core.config import AppSecuritySettings, DatabaseSettings, ResolvedDbTarget
from app.database.session import create_postgres_engine, create_session_factory, dispose_engine
from app.domains.backup.catalog import apply_retention
from app.domains.backup.crypto import generate_key_file, load_key_from_file
from app.domains.backup.destinations import init_backup_destination
from app.domains.backup.engine import create_backup, verify_backup_set
from app.domains.backup.restore import restore_backup
from app.domains.storage import Storage
from tests.test_backup_restore_and_dr_rehearsal import _DisposablePgCluster


def _process_working_set_bytes() -> int:
    if os.name != "nt":
        import resource

        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024)
    import ctypes
    from ctypes import wintypes

    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = PROCESS_MEMORY_COUNTERS()
    counters.cb = ctypes.sizeof(counters)
    k32 = ctypes.windll.kernel32
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
    k32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
    hproc = k32.GetCurrentProcess()
    k32.K32GetProcessMemoryInfo(hproc, ctypes.byref(counters), counters.cb)
    return int(counters.PeakWorkingSetSize)


def _dir_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def _build_sized_pdf(payload_bytes: int, seed_byte: bytes) -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    if payload_bytes > 0:
        stream = DecodedStreamObject()
        stream.set_data(b"%" + (seed_byte * payload_bytes) + b"\n")
        page[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _seed_workload(
    cluster: _DisposablePgCluster,
    dbname: str,
    vault_root: Path,
    *,
    num_notes: int,
    num_unique_pdfs: int,
    pdf_payload_bytes: int,
    duplicate_attachments: int,
) -> dict[str, int]:
    import psycopg

    sec = AppSecuritySettings(environment="test", storage_root=vault_root)
    store = Storage(sec)

    owner_pw = "Benchmark-Synthetic-Owner-2026!"
    pw_hash = PasswordHasher().hash(owner_pw)

    with psycopg.connect(
        host="127.0.0.1", port=cluster.port, dbname=dbname, user="siriusos_app", password=cluster.app_pw
    ) as conn:
        conn.execute(
            "INSERT INTO owners (username, display_name, password_hash) VALUES ('owner', 'Bench', %s)",
            (pw_hash,),
        )
        # Seed notes + tasks + revisions
        for i in range(num_notes):
            nid = uuid.uuid4()
            tid = uuid.uuid4()
            conn.execute("INSERT INTO workspace_entities (id, entity_type) VALUES (%s, 'note')", (nid,))
            conn.execute(
                "INSERT INTO notes (id, title, content_html, plain_text) VALUES (%s, %s, %s, %s)",
                (nid, f"Benchmark Note {i}", f"<p>Note content {i} with math $E=mc^2$</p>", f"Note content {i} with math"),
            )
            conn.execute(
                "INSERT INTO note_revisions (note_id, summary, title, content_html) VALUES (%s, 'rev1', %s, '<p>rev</p>')",
                (nid, f"Benchmark Note {i}"),
            )
            conn.execute("INSERT INTO workspace_entities (id, entity_type) VALUES (%s, 'task')", (tid,))
            conn.execute(
                "INSERT INTO tasks (id, title, status, priority) VALUES (%s, %s, 'todo', 'medium')",
                (tid, f"Benchmark Task {i}"),
            )

        # Seed physical PDFs + logical attachments (including duplicates)
        unique_objs: list[tuple[uuid.UUID, str, int]] = []
        for idx in range(num_unique_pdfs):
            raw = _build_sized_pdf(pdf_payload_bytes, bytes([65 + (idx % 26)]))
            sha = hashlib.sha256(raw).hexdigest()
            obj_path = store.path(sha, create=True)
            obj_path.write_bytes(raw)
            fobj_id = conn.execute(
                "INSERT INTO file_objects (content_hash, byte_size, mime_type, storage_key, upload_status, integrity_status) "
                "VALUES (%s, %s, 'application/pdf', %s, 'ready', 'verified') RETURNING id",
                (sha, len(raw), f"objects/{sha[:2]}/{sha[2:4]}/{sha}"),
            ).fetchone()[0]
            unique_objs.append((fobj_id, sha, len(raw)))

        logical_count = 0
        for rep in range(1 + duplicate_attachments):
            for idx, (fobj_id, sha, size) in enumerate(unique_objs):
                att_id = uuid.uuid4()
                conn.execute("INSERT INTO workspace_entities (id, entity_type) VALUES (%s, 'attachment')", (att_id,))
                conn.execute(
                    "INSERT INTO attachments (id, file_object_id, name, original_name, mime_type, size_bytes, file_kind, content_hash) "
                    "VALUES (%s, %s, %s, %s, 'application/pdf', %s, 'pdf', %s)",
                    (att_id, fobj_id, f"doc-{rep}-{idx}.pdf", f"doc-{rep}-{idx}.pdf", size, sha),
                )
                logical_count += 1
        conn.commit()

        db_size_bytes = int(
            conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]
        )

    return {
        "databaseBytes": db_size_bytes,
        "vaultBytes": store.published_bytes(),
        "logicalAttachments": logical_count,
        "uniqueObjects": num_unique_pdfs,
    }


def run_profile(
    name: str,
    *,
    num_notes: int,
    num_unique_pdfs: int,
    pdf_payload_bytes: int,
    duplicate_attachments: int,
) -> dict[str, object]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        mig_pw = secrets.token_urlsafe(24)
        app_pw = secrets.token_urlsafe(24)
        cluster = _DisposablePgCluster(root / "pg-src", migrator_pw=mig_pw, app_pw=app_pw)
        cluster.start()
        try:
            cluster.create_sirius_db("bench_src")
            cluster.run_alembic("bench_src", "upgrade", "head")
            vault = root / "vault-src"
            seeded = _seed_workload(
                cluster,
                "bench_src",
                vault,
                num_notes=num_notes,
                num_unique_pdfs=num_unique_pdfs,
                pdf_payload_bytes=pdf_payload_bytes,
                duplicate_attachments=duplicate_attachments,
            )

            sec = AppSecuritySettings(environment="test", storage_root=vault)
            store = Storage(sec)
            bk_dest = init_backup_destination(root / "bk-dest", role="primary", environment="test", cfg=sec)
            key_path = root / "bench.bkey"
            generate_key_file(key_path)
            key_spec = load_key_from_file(key_path)
            mig_target = ResolvedDbTarget(
                host="127.0.0.1", port=cluster.port, database="bench_src", user="siriusos_migrator", password=mig_pw, role_kind="test"
            )

            # Create one baseline backup so retention verification + pruning can be measured realistically
            create_backup(
                db_target=mig_target,
                store=store,
                dest=bk_dest,
                sec_cfg=sec,
                key_spec=key_spec,
                require_encryption=True,
            )

            tracemalloc.start()
            disk_before = shutil.disk_usage(root).free
            t0 = time.perf_counter()
            bk_res = create_backup(
                db_target=mig_target,
                store=store,
                dest=bk_dest,
                sec_cfg=sec,
                key_spec=key_spec,
                require_encryption=True,
            )
            disk_after_backup = shutil.disk_usage(root).free
            _, peak_py_bk = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            bid = bk_res["backupId"]
            final_bk_bytes = _dir_bytes(bk_dest.backups_dir / bid)

            # Standalone verify timing
            ver_t0 = time.perf_counter()
            verify_backup_set(bk_dest.backups_dir / bid, key_spec=key_spec)
            standalone_verify_ms = round((time.perf_counter() - ver_t0) * 1000.0, 2)

            # Isolated restore timing
            tracemalloc.start()
            rest_mig = ResolvedDbTarget(
                host="127.0.0.1", port=cluster.port, database="bench_restored", user="siriusos_migrator", password=mig_pw, role_kind="test"
            )
            rest_app = ResolvedDbTarget(
                host="127.0.0.1", port=cluster.port, database="bench_restored", user="siriusos_app", password=app_pw, role_kind="test"
            )
            rest_res = restore_backup(
                backup_id=bid,
                dest=bk_dest,
                target_db_migrator=rest_mig,
                target_db_app=rest_app,
                target_storage_root=root / "vault-restored",
                target_environment="test",
                dev_db_cfg=DatabaseSettings(),
                sec_cfg=sec,
                admin_user=cluster.admin_user,
                admin_password=cluster.admin_pw,
                key_spec=key_spec,
                create_target_db=True,
                revoke_restored_sessions=True,
            )
            _, peak_py_rest = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            ret_t0 = time.perf_counter()
            ret_res = apply_retention(
                bk_dest,
                daily=1,
                weekly=0,
                monthly=0,
                key_spec=key_spec,
                confirm_prune=True,
            )
            retention_verify_ms = round((time.perf_counter() - ret_t0) * 1000.0, 2)
            assert len(ret_res["prunedIds"]) == 1

            return {
                "profile": name,
                **seeded,
                "finalBackupBytes": final_bk_bytes,
                "backupTimingsMs": bk_res["timingsMs"],
                "standaloneVerifyMs": standalone_verify_ms,
                "retentionVerificationMs": retention_verify_ms,
                "restoreTimingsMs": rest_res["timingsMs"],
                "peakTracedPyBackupBytes": peak_py_bk,
                "peakTracedPyRestoreBytes": peak_py_rest,
                "processPeakWorkingSetBytes": _process_working_set_bytes(),
                "diskDeltaAfterBackupBytes": max(0, disk_before - disk_after_backup),
            }
        finally:
            cluster.stop(destroy_data=True)


def main() -> int:
    profiles = [
        run_profile(
            "small",
            num_notes=50,
            num_unique_pdfs=3,
            pdf_payload_bytes=128 * 1024,
            duplicate_attachments=1,
        ),
        run_profile(
            "medium",
            num_notes=500,
            num_unique_pdfs=8,
            pdf_payload_bytes=4 * 1024 * 1024,
            duplicate_attachments=2,
        ),
        run_profile(
            "large",
            num_notes=1500,
            num_unique_pdfs=8,
            pdf_payload_bytes=24 * 1024 * 1024,
            duplicate_attachments=2,
        ),
    ]
    print(json.dumps(profiles, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
