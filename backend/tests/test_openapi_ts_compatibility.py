from __future__ import annotations

import json
from pathlib import Path
import re

import pytest

from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
DOMAIN_TS_PATH = REPO_ROOT / "src" / "types" / "domain.ts"
SETTINGS_TS_PATH = REPO_ROOT / "src" / "types" / "settings.ts"
FILE_STORAGE_TS_PATH = REPO_ROOT / "src" / "services" / "fileStorage.ts"
OPENAPI_JSON_PATH = REPO_ROOT / "docs" / "backend" / "openapi.v1.json"


def _parse_ts_interface_fields(source: str, interface_name: str, *, include_base_entity: bool = True) -> set[str]:
    pattern = re.compile(
        rf"export\s+interface\s+{re.escape(interface_name)}(?:\s+extends\s+BaseEntity)?\s*\{{(.*?)\n\}}",
        re.DOTALL,
    )
    match = pattern.search(source)
    assert match is not None, f"Could not find TypeScript interface {interface_name}"
    body = match.group(1)
    fields: set[str] = set()
    for line in body.splitlines():
        if not line.strip() or line.lstrip().startswith("//") or line.lstrip().startswith("/*"):
            continue
        m_field = re.match(r"^  ([a-zA-Z0-9_]+)\??:", line)
        if m_field:
            fields.add(m_field.group(1))
    if include_base_entity and "extends BaseEntity" in match.group(0):
        fields.update({"id", "createdAt", "updatedAt", "archivedAt", "deletedAt"})
    # Backend intentionally omits client-only prototype flag isDemo
    fields.discard("isDemo")
    return fields


def test_openapi_matches_exported_json_and_typescript_contracts() -> None:
    spec = app.openapi()
    schemas = spec["components"]["schemas"]

    assert OPENAPI_JSON_PATH.exists(), "docs/backend/openapi.v1.json must be kept in sync"
    exported = json.loads(OPENAPI_JSON_PATH.read_text(encoding="utf-8"))
    assert exported == spec, "docs/backend/openapi.v1.json is stale; re-export after API changes"

    domain_ts = DOMAIN_TS_PATH.read_text(encoding="utf-8")
    settings_ts = SETTINGS_TS_PATH.read_text(encoding="utf-8")
    file_storage_ts = FILE_STORAGE_TS_PATH.read_text(encoding="utf-8")

    # (OpenAPI Schema Name, TS source text, TS interface name, documented intentionally-different TS keys)
    contract_pairs: list[tuple[str, str, str, set[str]]] = [
        ("CollectionRead", domain_ts, "Collection", set()),
        ("TagRead", domain_ts, "Tag", set()),
        ("ResourceRead", domain_ts, "Resource", set()),
        ("InboxRead", domain_ts, "InboxItem", {"notes"}),  # Backend unifies inbox text under `content`; DB maps notes=content
        ("NoteRead", domain_ts, "Note", set()),
        ("NoteRevisionRead", domain_ts, "NoteRevision", set()),
        ("AttachmentRead", domain_ts, "Attachment", {"blobKey", "objectUrl"}),  # Binaries deferred to Phase 2.4
        ("TaskRead", domain_ts, "Task", set()),
        ("ProjectRead", domain_ts, "Project", set()),
        ("MilestoneRead", domain_ts, "Milestone", set()),
        ("ProjectLogRead", domain_ts, "ProjectLogEntry", set()),
        ("ProjectExperimentRead", domain_ts, "ProjectExperiment", set()),
        ("LearningTrackRead", domain_ts, "LearningTrack", set()),
        ("LearningModuleRead", domain_ts, "LearningModule", set()),
        ("LearningTopicRead", domain_ts, "LearningTopic", set()),
        ("LearningActivityRead", domain_ts, "LearningActivity", set()),
        ("PracticeQuestionRead", domain_ts, "PracticeQuestion", set()),
        ("RevisionAttemptRead", domain_ts, "RevisionAttempt", set()),
        ("LearningSessionRead", domain_ts, "LearningSession", set()),
        ("GoalRead", domain_ts, "Goal", set()),
        ("CalendarEventRead", domain_ts, "CalendarEvent", set()),
        ("FocusSessionRead", domain_ts, "FocusSession", set()),
        ("DatabasePropertyRead", domain_ts, "DatabaseProperty", set()),
        ("DatabaseRecordRead", domain_ts, "DatabaseRecord", set()),
        ("DatabaseViewRead", domain_ts, "DatabaseViewConfig", set()),
        ("CustomDatabaseRead", domain_ts, "CustomDatabase", set()),
        ("ActivityRecordRead", domain_ts, "ActivityRecord", set()),
        ("SavedCustomViewRead", domain_ts, "SavedCustomView", set()),
        ("WorkspacePreferencesRead", settings_ts, "WorkspacePreferences", set()),
        ("BoundedSnapshotResponse", domain_ts, "WorkspaceSnapshot", set()),
        ("StorageUsageResponse", file_storage_ts, "StorageUsage", set()),
    ]

    for openapi_name, ts_text, ts_iface, documented_deltas in contract_pairs:
        assert openapi_name in schemas, f"Missing OpenAPI schema {openapi_name}"
        api_props = set(schemas[openapi_name].get("properties", {}).keys())
        ts_fields = _parse_ts_interface_fields(ts_text, ts_iface)
        missing_in_api = ts_fields - api_props - documented_deltas
        assert not missing_in_api, (
            f"TypeScript {ts_iface} fields missing from API {openapi_name}: {sorted(missing_in_api)}"
        )

    # Phase 2.2 / 2.2.1 auth endpoints intentionally use snake_case; all Phase 2.3 domain schemas use camelCase
    auth_legacy_schemas = {
        "CsrfTokenResponse",
        "PasswordPolicySummary",
        "AuthStatusResponse",
        "SetupOwnerRequest",
        "SetupOwnerResponse",
        "UnlockRequest",
        "OwnerIdentitySummary",
        "UnlockResponse",
        "AuthenticatedMeResponse",
        "SessionSummaryItem",
        "SessionListResponse",
        "LogoutResponse",
        "ChangePasswordRequest",
        "ChangePasswordResponse",
        "SecurityEventItem",
        "SecurityEventsResponse",
        "ProtectedVerifyResponse",
        "HTTPValidationError",
        "ValidationError",
    }
    for name, schema_def in schemas.items():
        if name in auth_legacy_schemas or "Error" in name:
            continue
        for prop_key in schema_def.get("properties", {}):
            if "_" in prop_key:
                pytest.fail(f"Non-camelCase field '{prop_key}' found in OpenAPI schema '{name}'")
