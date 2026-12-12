from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import Engine

from app.auth.password import Argon2PasswordService
from app.auth.service import initialize_owner
from app.core.config import AppSecuritySettings, DatabaseSettings
from app.database.session import create_session_factory
from app.main import create_app

TEST_PASSPHRASE = "aurora telescope obsidian cedar-horizon 2026!"


async def _unlock_owner(app_engine: Engine, client: httpx.AsyncClient) -> str:
    sf = create_session_factory(app_engine)
    hasher = Argon2PasswordService()
    initialize_owner(
        sf,
        username="owner",
        display_name="Owner",
        password=TEST_PASSPHRASE,
        confirm_password=TEST_PASSPHRASE,
        password_service=hasher,
        settings=AppSecuritySettings(environment="test"),
    )
    csrf_pre = (await client.get("/api/v1/auth/csrf")).json()["csrf_token"]
    unlock = await client.post(
        "/api/v1/auth/unlock",
        json={"password": TEST_PASSPHRASE},
        headers={"X-CSRF-Token": csrf_pre},
    )
    assert unlock.status_code == 200
    return unlock.json()["csrf_token"]


@pytest.mark.anyio
async def test_workflow_d_learning_os_revisions_and_skills(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    app = create_app(db_settings=test_settings, security_settings=AppSecuritySettings(environment="test"), engine=app_engine)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _unlock_owner(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}

        # Create track A & track B (prerequisite cycle guard)
        tr_a = (
            await client.post(
                "/api/v1/learning/tracks",
                json={
                    "name": "Databases Foundation",
                    "objective": "Understand storage engines & B-Trees",
                    "favorite": True,
                    "modules": [
                        {
                            "title": "Module 1",
                            "topics": [
                                {"title": "MVCC & Locking", "completed": True, "competencyLevel": 4},
                                {"title": "WAL Internals", "completed": False, "competencyLevel": 2},
                            ],
                        }
                    ],
                },
                headers=hdrs,
            )
        ).json()
        assert tr_a["totalTopics"] == 2 and tr_a["completedTopics"] == 1 and tr_a["completionPct"] == 50

        mod1 = tr_a["modules"][0]
        top_mvcc = mod1["topics"][0]
        top_wal = mod1["topics"][1]

        tr_b = (
            await client.post(
                "/api/v1/learning/tracks",
                json={"name": "Distributed Storage", "prerequisiteTrackIds": [tr_a["id"]]},
                headers=hdrs,
            )
        ).json()

        r_pcycle = await client.patch(
            f"/api/v1/learning/tracks/{tr_a['id']}",
            json={"prerequisiteTrackIds": [tr_b["id"]]},
            headers={**hdrs, "If-Match": f'"{tr_a["version"]}"'},
        )
        assert r_pcycle.status_code == 422

        # Spaced repetition recall attempts (defaults [1, 3, 7, 14, 30]):
        # Confidence 4 on first review (current=1 -> next=3)
        att_1 = await client.post(
            f"/api/v1/revisions/{top_wal['id']}/attempts",
            json={"confidence": 4, "notes": "Reviewed ARIES algorithm"},
            headers={**hdrs, "If-Match": str(top_wal["version"]), "Idempotency-Key": "rev-1"},
        )
        assert att_1.status_code == 201
        assert att_1.json()["nextIntervalDays"] == 3
        assert att_1.json()["topic"]["recallConfidence"] == 4

        # Patching track modules preserves existing topic revision history!
        patched_tr = (
            await client.patch(
                f"/api/v1/learning/tracks/{tr_a['id']}",
                json={
                    "modules": [
                        {
                            "id": mod1["id"],
                            "title": "Module 1 Revised",
                            "topics": [
                                {"id": top_mvcc["id"], "title": "MVCC & Locking", "completed": True, "competencyLevel": 5},
                                {"id": top_wal["id"], "title": "WAL Internals", "completed": False, "competencyLevel": 2},
                            ],
                        }
                    ]
                },
                headers={**hdrs, "If-Match": f'"{tr_a["version"]}"'},
            )
        ).json()
        wal_after_patch = next(t for t in patched_tr["modules"][0]["topics"] if t["id"] == top_wal["id"])
        assert len(wal_after_patch["revisionHistory"]) == 1

        # Confidence 1 resets interval to intervals[0] == 1 & puts topic in difficult queue
        att_2 = await client.post(
            f"/api/v1/revisions/{top_wal['id']}/attempts",
            json={"confidence": 1, "notes": "Forgot checkpoint LSN"},
            headers={**hdrs, "If-Match": str(wal_after_patch["version"])},
        )
        assert att_2.status_code == 201 and att_2.json()["nextIntervalDays"] == 1

        diff_q = (await client.get("/api/v1/revisions/queue?filter=difficult")).json()
        assert any(item["topic"]["id"] == top_wal["id"] for item in diff_q["items"])
        up_q = (await client.get("/api/v1/revisions/queue?filter=upcoming")).json()
        assert any(item["topic"]["id"] == top_wal["id"] for item in up_q["items"])

        # Manual schedule clear + study session logging
        sched_clr = (
            await client.patch(
                f"/api/v1/revisions/{top_wal['id']}/schedule",
                json={"nextRevisionDate": None},
                headers={**hdrs, "If-Match": f'"{att_2.json()["topic"]["version"]}"'},
            )
        ).json()
        assert sched_clr["nextRevisionDate"] is None

        now = datetime.now(timezone.utc)
        sess_r = await client.post(
            "/api/v1/learning/sessions",
            json={
                "trackId": tr_a["id"],
                "topicId": top_wal["id"],
                "startTime": (now - timedelta(minutes=40)).isoformat(),
                "endTime": now.isoformat(),
                "durationMinutes": 40,
                "summary": "Studied checkpoints",
            },
            headers=hdrs,
        )
        assert sess_r.status_code == 201

        # Mismatched topic/track in learning session -> 422
        sess_bad = await client.post(
            "/api/v1/learning/sessions",
            json={
                "trackId": tr_b["id"],
                "topicId": top_wal["id"],
                "startTime": (now - timedelta(minutes=10)).isoformat(),
                "endTime": now.isoformat(),
                "durationMinutes": 10,
            },
            headers=hdrs,
        )
        assert sess_bad.status_code == 422

        # Granular question + activity + Skills matrix summary
        mvcc_after_patch = next(t for t in patched_tr["modules"][0]["topics"] if t["id"] == top_mvcc["id"])
        q_r = await client.post(
            f"/api/v1/learning/topics/{top_mvcc['id']}/questions",
            json={"prompt": "What is snapshot isolation?", "answer": "Read committed at txn start.", "difficulty": "medium"},
            headers={**hdrs, "If-Match": str(mvcc_after_patch["version"])},
        )
        assert q_r.status_code == 201

        skills = (await client.get("/api/v1/skills/summary")).json()
        assert skills["totalTracks"] == 2 and skills["totalTopics"] == 2
        assert skills["masteredTopics"] == 1
        assert skills["overallAverageCompetency"] == 3.5


@pytest.mark.anyio
async def test_workflow_e_custom_databases_typed_cells_and_schema_changes(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    app = create_app(db_settings=test_settings, security_settings=AppSecuritySettings(environment="test"), engine=app_engine)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _unlock_owner(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}

        note = (await client.post("/api/v1/notes", json={"title": "Linked Architecture"}, headers=hdrs)).json()

        db_created = (
            await client.post(
                "/api/v1/databases",
                json={
                    "name": "Engineering Matrix",
                    "properties": [
                        {"id": "p-title", "name": "Item", "type": "text"},
                        {"id": "p-num", "name": "Score", "type": "number"},
                        {"id": "p-date", "name": "Due", "type": "date"},
                        {"id": "p-flag", "name": "Ready", "type": "checkbox"},
                        {"id": "p-tags", "name": "Area", "type": "multi_select", "options": ["Core", "Security"]},
                        {"id": "p-url", "name": "Link", "type": "url"},
                        {"id": "p-rel", "name": "Note Ref", "type": "relation", "relationTarget": "notes"},
                    ],
                    "views": [
                        {"id": "v-tbl", "name": "Table", "type": "table", "sortByPropertyId": "p-num", "sortDir": "desc"}
                    ],
                },
                headers=hdrs,
            )
        ).json()
        db_id = db_created["id"]

        # Create typed record + validate bad cell inputs rejected 422
        rec_r = await client.post(
            f"/api/v1/databases/{db_id}/records",
            json={
                "values": {
                    "p-title": "DB-1",
                    "p-num": 42,
                    "p-date": "2026-12-15",
                    "p-flag": True,
                    "p-tags": ["Core", "Security"],
                    "p-url": "https://postgresql.org",
                    "p-rel": note["id"],
                }
            },
            headers=hdrs,
        )
        assert rec_r.status_code == 201
        rec_id = rec_r.json()["id"]
        assert rec_r.json()["values"]["p-num"] == 42

        for bad_prop, bad_val in (
            ("p-num", True),
            ("p-url", "javascript:alert(1)"),
            ("p-tags", ["NonExistentOption"]),
            ("p-date", "15-12-2026"),
        ):
            r_bad_cell = await client.put(
                f"/api/v1/databases/{db_id}/records/{rec_id}/cells/{bad_prop}",
                json={"value": bad_val},
                headers={**hdrs, "If-Match": '"1"'},
            )
            assert r_bad_cell.status_code == 422

        # Clearing a URL cell via empty string sets SQL NULL safely without violating url trigger
        clr_url = await client.put(
            f"/api/v1/databases/{db_id}/records/{rec_id}/cells/p-url",
            json={"value": ""},
            headers={**hdrs, "If-Match": '"1"'},
        )
        assert clr_url.status_code == 200 and clr_url.json()["values"]["p-url"] is None
        rec_ver_after_clr = clr_url.json()["version"]

        # Strict schema type change conflict on incompatible cells (text 'DB-1' -> number -> 409)
        strict_fail = await client.patch(
            f"/api/v1/databases/{db_id}/properties/p-title",
            json={"type": "number", "conversionPolicy": "strict"},
            headers={**hdrs, "If-Match": (await client.get(f"/api/v1/databases/{db_id}")).headers["etag"]},
        )
        assert strict_fail.status_code == 409

        # clear_incompatible drops incompatible 'DB-1' cleanly without breaking DB trigger
        clear_ok = await client.patch(
            f"/api/v1/databases/{db_id}/properties/p-title",
            json={"type": "number", "conversionPolicy": "clear_incompatible"},
            headers={**hdrs, "If-Match": (await client.get(f"/api/v1/databases/{db_id}")).headers["etag"]},
        )
        assert clear_ok.status_code == 200

        # Compatible transition (number 42 -> text "42") preserves cell value!
        num_to_text = await client.patch(
            f"/api/v1/databases/{db_id}/properties/p-num",
            json={"type": "text", "conversionPolicy": "strict"},
            headers={**hdrs, "If-Match": (await client.get(f"/api/v1/databases/{db_id}")).headers["etag"]},
        )
        assert num_to_text.status_code == 200

        # Concurrent cell update vs schema conversion serializes cleanly under parent DB lock
        c1, c2 = await asyncio.gather(
            client.put(
                f"/api/v1/databases/{db_id}/records/{rec_id}/cells/p-num",
                json={"value": "99"},
                headers={**hdrs, "If-Match": f'"{rec_ver_after_clr}"'},
            ),
            client.patch(
                f"/api/v1/databases/{db_id}/properties/p-num",
                json={"type": "long_text", "conversionPolicy": "clear_incompatible"},
                headers={**hdrs, "If-Match": (await client.get(f"/api/v1/databases/{db_id}")).headers["etag"]},
            ),
        )
        assert c1.status_code == 200 and c2.status_code == 200
        fetched_rec = (await client.get(f"/api/v1/databases/{db_id}/records")).json()["items"][0]
        assert fetched_rec["values"]["p-num"] == "99"
