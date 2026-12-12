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
async def test_workflow_c_tasks_recurrence_and_projects(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    app = create_app(db_settings=test_settings, security_settings=AppSecuritySettings(environment="test"), engine=app_engine)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _unlock_owner(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}

        # Create Project with manual -> milestones -> tasks progress modes
        proj = (
            await client.post(
                "/api/v1/projects",
                json={
                    "name": "SiriusOS API",
                    "category": "software",
                    "status": "active",
                    "targetDate": "2026-12-20",
                    "progressMode": "tasks",
                    "favorite": True,
                    "pinned": True,
                },
                headers=hdrs,
            )
        ).json()
        assert proj["progressPct"] == 0

        # Add Tasks + Subtasks + Kanban + Progress Calculation
        t1 = (
            await client.post(
                "/api/v1/tasks",
                json={
                    "title": "Design Schemas",
                    "status": "done",
                    "priority": "high",
                    "projectId": proj["id"],
                    "subtasks": [{"title": "DTOs", "completed": True}],
                },
                headers=hdrs,
            )
        ).json()
        t2 = (
            await client.post(
                "/api/v1/tasks",
                json={
                    "title": "Ship Endpoints",
                    "status": "in_progress",
                    "priority": "urgent",
                    "dueDate": "2026-12-07",
                    "pinnedToday": True,
                    "projectId": proj["id"],
                    "dependencyIds": [t1["id"]],
                },
                headers=hdrs,
            )
        ).json()

        proj_after_tasks = (await client.get(f"/api/v1/projects/{proj['id']}")).json()
        assert proj_after_tasks["totalTasksCount"] == 2
        assert proj_after_tasks["completedTasksCount"] == 1
        assert proj_after_tasks["progressPct"] == 50

        kanban = (await client.get(f"/api/v1/tasks/kanban?projectId={proj['id']}")).json()
        assert len(kanban["done"]) == 1 and len(kanban["inProgress"]) == 1

        # Add Milestone, Log, Experiment + switch progressMode to milestones + delete helpers
        ms_added = (
            await client.post(
                f"/api/v1/projects/{proj['id']}/milestones",
                json={"title": "MVP Ready", "targetDate": "2026-12-10", "completed": True},
                headers={**hdrs, "If-Match": str(proj_after_tasks["version"])},
            )
        ).json()
        ms_id = ms_added["milestones"][0]["id"]

        log_added = (
            await client.post(
                f"/api/v1/projects/{proj['id']}/logs",
                json={"title": "Architecture check", "content": "All tables verified"},
                headers={**hdrs, "If-Match": str(ms_added["version"])},
            )
        ).json()
        log_id = log_added["logs"][0]["id"]

        exp_added = (
            await client.post(
                f"/api/v1/projects/{proj['id']}/experiments",
                json={"title": "PG Index Check", "hypothesis": "GIN speeds FTS", "status": "validated"},
                headers={**hdrs, "If-Match": str(log_added["version"])},
            )
        ).json()
        exp_id = exp_added["experiments"][0]["id"]

        switched = (
            await client.patch(
                f"/api/v1/projects/{proj['id']}",
                json={"progressMode": "milestones"},
                headers={**hdrs, "If-Match": f'"{exp_added["version"]}"'},
            )
        ).json()
        assert switched["progressPct"] == 100

        # Delete child log/experiment cleanly
        after_del = (
            await client.delete(f"/api/v1/projects/{proj['id']}/logs/{log_id}", headers={**hdrs, "If-Match": str(switched["version"])})
        ).json()
        assert len(after_del["logs"]) == 0
        after_del_exp = (
            await client.delete(f"/api/v1/projects/{proj['id']}/experiments/{exp_id}", headers={**hdrs, "If-Match": str(after_del["version"])})
        ).json()
        assert len(after_del_exp["experiments"]) == 0

        # Recurrence task + concurrent recurrence check race + idempotency
        await client.post(
            "/api/v1/tasks",
            json={
                "title": "Daily Standup",
                "status": "done",
                "dueDate": "2026-12-01",
                "recurrence": {"frequency": "daily", "interval": 1, "lastGeneratedDate": "2026-12-05"},
            },
            headers=hdrs,
        )
        # Run concurrent recurrence check for 2026-12-07 -> should generate exact 2 instances (06, 07) ONCE!
        rec_a, rec_b = await asyncio.gather(
            client.post("/api/v1/tasks/recurrence-check", json={"referenceDate": "2026-12-07"}, headers=hdrs),
            client.post("/api/v1/tasks/recurrence-check", json={"referenceDate": "2026-12-07"}, headers=hdrs),
        )
        assert rec_a.status_code == 200 and rec_b.status_code == 200
        total_gen = rec_a.json()["generatedCount"] + rec_b.json()["generatedCount"]
        assert total_gen == 2

        # Concurrent mutual task dependency cycle -> one succeeds, one rejected 422
        ta = (await client.post("/api/v1/tasks", json={"title": "Task A"}, headers=hdrs)).json()
        tb = (await client.post("/api/v1/tasks", json={"title": "Task B"}, headers=hdrs)).json()
        r_da, r_db = await asyncio.gather(
            client.patch(
                f"/api/v1/tasks/{ta['id']}",
                json={"dependencyIds": [tb["id"]]},
                headers={**hdrs, "If-Match": f'"{ta["version"]}"'},
            ),
            client.patch(
                f"/api/v1/tasks/{tb['id']}",
                json={"dependencyIds": [ta["id"]]},
                headers={**hdrs, "If-Match": f'"{tb["version"]}"'},
            ),
        )
        assert sorted([r_da.status_code, r_db.status_code]) == [200, 422]


@pytest.mark.anyio
async def test_workflow_f_goals_calendar_agenda_and_focus(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    app = create_app(db_settings=test_settings, security_settings=AppSecuritySettings(environment="test"), engine=app_engine)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _unlock_owner(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}

        # Goals & cycle protection
        g_parent = (
            await client.post(
                "/api/v1/goals",
                json={
                    "title": "Master Systems Engineering",
                    "horizon": "yearly",
                    "status": "in_progress",
                    "targetDate": "2026-12-30",
                    "progressMode": "milestones",
                    "milestones": [
                        {"title": "M1", "completed": True},
                        {"title": "M2", "completed": False},
                    ],
                },
                headers=hdrs,
            )
        ).json()
        assert g_parent["progressPct"] == 50

        g_child = (
            await client.post(
                "/api/v1/goals",
                json={"title": "PostgreSQL Mastery", "parentGoalId": g_parent["id"], "horizon": "quarterly"},
                headers=hdrs,
            )
        ).json()
        r_gcycle = await client.patch(
            f"/api/v1/goals/{g_parent['id']}",
            json={"parentGoalId": g_child["id"]},
            headers={**hdrs, "If-Match": f'"{g_parent["version"]}"'},
        )
        assert r_gcycle.status_code == 422

        # Linked task on g_child + calendar event + unified agenda aggregation
        t_goal = (
            await client.post(
                "/api/v1/tasks",
                json={
                    "title": "Read PG Internals",
                    "dueDate": "2026-12-12",
                    "goalId": g_child["id"],
                    "status": "todo",
                },
                headers=hdrs,
            )
        ).json()

        bad_ev = await client.post(
            "/api/v1/calendar/events",
            json={
                "title": "Invalid Time Order",
                "date": "2026-12-12",
                "startTime": "15:00",
                "endTime": "14:00",
                "allDay": False,
            },
            headers=hdrs,
        )
        assert bad_ev.status_code == 422

        ev = (
            await client.post(
                "/api/v1/calendar/events",
                json={
                    "title": "Architecture Review",
                    "date": "2026-12-12",
                    "startTime": "10:00",
                    "endTime": "11:30",
                    "allDay": False,
                    "category": "project",
                    "linkedEntity": {"type": "goal", "id": g_parent["id"]},
                },
                headers=hdrs,
            )
        ).json()

        agenda = (await client.get("/api/v1/calendar/agenda?startDate=2026-12-01&endDate=2026-12-31")).json()
        source_types = {it["sourceType"] for it in agenda["items"]}
        assert "calendar_event" in source_types
        assert "task" in source_types
        assert "goal_deadline" in source_types

        # Focus Session idempotency + summary
        now = datetime.now(timezone.utc)
        focus_payload = {
            "title": "Deep Work: Indexes",
            "focusDurationMinutes": 25,
            "breakDurationMinutes": 5,
            "startedAt": (now - timedelta(minutes=25)).isoformat(),
            "endedAt": now.isoformat(),
            "elapsedSeconds": 1500,
            "status": "completed",
            "taskId": t_goal["id"],
        }
        f1 = await client.post(
            "/api/v1/focus/sessions",
            json=focus_payload,
            headers={**hdrs, "Idempotency-Key": "focus-1"},
        )
        f2_replay = await client.post(
            "/api/v1/focus/sessions",
            json=focus_payload,
            headers={**hdrs, "Idempotency-Key": "focus-1"},
        )
        assert f1.status_code == 201
        assert f2_replay.status_code == 201
        assert f2_replay.headers.get("x-idempotent-replay") == "true"

        summary = (await client.get("/api/v1/focus/summary")).json()
        assert summary["todayMinutes"] == 25
        assert summary["todaySessions"] == 1
        assert summary["completedSessions"] == 1
