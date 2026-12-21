# SiriusOS — Complete REST API Specification (Phase 2.3)

## Phase 2.8 integration

GET /api/v1/learning/tracks accepts summary=true. GET /api/v1/workspace/snapshot accepts learningSummary=true. Both preserve totals and module outlines. GET /api/v1/learning/tracks/{track_id}/topics accepts limit and offset. DatabaseRecordRead preserves the existing dense values object. Its missingKeys array identifies absent cells. Its emptyTextKeys array identifies explicit empty text and long-text values. A null value in neither list is an explicit null. Empty strings for non-text controls still follow their type-specific clearing rules. See [OpenAPI](openapi.v1.json) for response contracts.

## Phase 2.4 update

The [attachment contract](FILE_STORAGE_API_CONTRACTS.md) replaces earlier deferred binary responses. Use the generated OpenAPI for exact operations.

## Earlier design record

Derived directly from [openapi.v1.json](./openapi.v1.json) (`app.openapi()`, version `0.3.0`).
- **Total Endpoint Paths:** 119
- **Total HTTP Operations:** 174 across **33** resource groups (`tags`)
- **Wire Case Convention:** Phase 2.2 auth/health endpoints preserve `snake_case`; all Phase 2.3 domain endpoints under `/api/v1/*` accept and emit `camelCase` JSON.

## Endpoint Inventory by Tag

### `activity` (2 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/activity` | Owner Session | Implemented | List Activities Endpoint |
| `POST` | `/api/v1/activity/events` | Owner + CSRF + JSON | Implemented | Create Activity Event Endpoint |

### `analytics` (1 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/analytics/overview` | Owner Session | Implemented | Get Analytics Overview Endpoint |

### `attachments` (7 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/attachments` | Owner Session | Implemented | List Attachments Endpoint |
| `GET` | `/api/v1/attachments/stats` | Owner Session | Implemented | Get Attachment Stats Endpoint |
| `POST` | `/api/v1/attachments/upload` | Owner + CSRF + JSON | 501 Deferred | Deferred Binary Upload Endpoint |
| `GET` | `/api/v1/attachments/{attachment_id}` | Owner Session | Implemented | Get Attachment Endpoint |
| `PATCH` | `/api/v1/attachments/{attachment_id}` | Owner + CSRF + JSON | Implemented | Update Attachment Metadata Endpoint |
| `DELETE` | `/api/v1/attachments/{attachment_id}` | Owner + CSRF + JSON | Implemented | Soft Delete Attachment Endpoint |
| `GET` | `/api/v1/attachments/{attachment_id}/content` | Owner Session | 501 Deferred | Deferred Binary Content Endpoint |

### `auth-protected` (8 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `POST` | `/api/v1/auth/logout` | Owner + CSRF + JSON | Implemented | Logout Current Session |
| `POST` | `/api/v1/auth/logout-all` | Owner + CSRF + JSON | Implemented | Logout All Sessions |
| `GET` | `/api/v1/auth/me` | Owner Session | Implemented | Auth Me |
| `POST` | `/api/v1/auth/password` | Owner + CSRF + JSON | Implemented | Change Password Endpoint |
| `GET` | `/api/v1/auth/security-events` | Owner Session | Implemented | Get Security Events |
| `GET` | `/api/v1/auth/sessions` | Owner Session | Implemented | Get Active Sessions |
| `DELETE` | `/api/v1/auth/sessions/{session_id}` | Owner + CSRF + JSON | Implemented | Revoke Session By Id |
| `GET` | `/api/v1/auth/verify` | Owner Session | Implemented | Protected Verify Probe |

### `calendar` (6 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/calendar/agenda` | Owner Session | Implemented | Get Unified Agenda Endpoint |
| `GET` | `/api/v1/calendar/events` | Owner Session | Implemented | List Calendar Events Endpoint |
| `POST` | `/api/v1/calendar/events` | Owner + CSRF + JSON | Implemented | Create Calendar Event Endpoint |
| `GET` | `/api/v1/calendar/events/{event_id}` | Owner Session | Implemented | Get Calendar Event Endpoint |
| `PATCH` | `/api/v1/calendar/events/{event_id}` | Owner + CSRF + JSON | Implemented | Update Calendar Event Endpoint |
| `DELETE` | `/api/v1/calendar/events/{event_id}` | Owner + CSRF + JSON | Implemented | Soft Delete Calendar Event Endpoint |

### `collections` (7 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/collections` | Owner Session | Implemented | List Collections Endpoint |
| `POST` | `/api/v1/collections` | Owner + CSRF + JSON | Implemented | Create Collection Endpoint |
| `GET` | `/api/v1/collections/tree` | Owner Session | Implemented | Get Collection Tree Endpoint |
| `GET` | `/api/v1/collections/{collection_id}` | Owner Session | Implemented | Get Collection Endpoint |
| `PATCH` | `/api/v1/collections/{collection_id}` | Owner + CSRF + JSON | Implemented | Update Collection Endpoint |
| `DELETE` | `/api/v1/collections/{collection_id}` | Owner + CSRF + JSON | Implemented | Soft Delete Collection Endpoint |
| `GET` | `/api/v1/collections/{collection_id}/resources` | Owner Session | Implemented | List Collection Resources Endpoint |

### `dashboard` (1 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/dashboard/summary` | Owner Session | Implemented | Get Dashboard Summary Endpoint |

### `databases` (18 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/databases` | Owner Session | Implemented | List Databases Endpoint |
| `POST` | `/api/v1/databases` | Owner + CSRF + JSON | Implemented | Create Database Endpoint |
| `GET` | `/api/v1/databases/{database_id}` | Owner Session | Implemented | Get Database Endpoint |
| `PATCH` | `/api/v1/databases/{database_id}` | Owner + CSRF + JSON | Implemented | Update Database Endpoint |
| `DELETE` | `/api/v1/databases/{database_id}` | Owner + CSRF + JSON | Implemented | Soft Delete Database Endpoint |
| `POST` | `/api/v1/databases/{database_id}/properties` | Owner + CSRF + JSON | Implemented | Add Database Property Endpoint |
| `POST` | `/api/v1/databases/{database_id}/properties/reorder` | Owner + CSRF + JSON | Implemented | Reorder Database Properties Endpoint |
| `PATCH` | `/api/v1/databases/{database_id}/properties/{property_key}` | Owner + CSRF + JSON | Implemented | Update Database Property Endpoint |
| `DELETE` | `/api/v1/databases/{database_id}/properties/{property_key}` | Owner + CSRF + JSON | Implemented | Delete Database Property Endpoint |
| `GET` | `/api/v1/databases/{database_id}/records` | Owner Session | Implemented | List Database Records Endpoint |
| `POST` | `/api/v1/databases/{database_id}/records` | Owner + CSRF + JSON | Implemented | Create Database Record Endpoint |
| `PATCH` | `/api/v1/databases/{database_id}/records/{record_id}` | Owner + CSRF + JSON | Implemented | Update Database Record Endpoint |
| `DELETE` | `/api/v1/databases/{database_id}/records/{record_id}` | Owner + CSRF + JSON | Implemented | Delete Database Record Endpoint |
| `PUT` | `/api/v1/databases/{database_id}/records/{record_id}/cells/{property_key}` | Owner + CSRF + JSON | Implemented | Update Database Cell Endpoint |
| `POST` | `/api/v1/databases/{database_id}/records/{record_id}/duplicate` | Owner + CSRF + JSON | Implemented | Duplicate Database Record Endpoint |
| `POST` | `/api/v1/databases/{database_id}/views` | Owner + CSRF + JSON | Implemented | Add Database View Endpoint |
| `PATCH` | `/api/v1/databases/{database_id}/views/{view_key}` | Owner + CSRF + JSON | Implemented | Update Database View Endpoint |
| `DELETE` | `/api/v1/databases/{database_id}/views/{view_key}` | Owner + CSRF + JSON | Implemented | Delete Database View Endpoint |

### `backup` (1 operation) + `deferred` (3 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/backup/status` | Owner Session (read-only) | Implemented (Phase 2.7) | Redacted backup catalog, age, and scheduler health status |
| `POST` | `/api/v1/backup/export` | Owner + CSRF + JSON | 501 Deferred | Deferred Backup Export Endpoint |
| `POST` | `/api/v1/backup/restore` | Owner + CSRF + JSON | 501 Deferred | Deferred Backup Restore Endpoint |
| `POST` | `/api/v1/migration/indexeddb` | Owner + CSRF + JSON | 501 Deferred | Deferred Indexeddb Migration Endpoint |

### `exports` (2 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/exports/notes` | Owner Session | Implemented | Export Notes Endpoint |
| `GET` | `/api/v1/exports/resources` | Owner Session | Implemented | Export Resources Endpoint |

### `favorites` (1 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/favorites` | Owner Session | Implemented | List Favorites Endpoint |

### `focus` (3 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/focus/sessions` | Owner Session | Implemented | List Focus Sessions Endpoint |
| `POST` | `/api/v1/focus/sessions` | Owner + CSRF + JSON | Implemented | Record Focus Session Endpoint |
| `GET` | `/api/v1/focus/summary` | Owner Session | Implemented | Get Focus Summary Endpoint |

### `goals` (5 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/goals` | Owner Session | Implemented | List Goals Endpoint |
| `POST` | `/api/v1/goals` | Owner + CSRF + JSON | Implemented | Create Goal Endpoint |
| `GET` | `/api/v1/goals/{goal_id}` | Owner Session | Implemented | Get Goal Endpoint |
| `PATCH` | `/api/v1/goals/{goal_id}` | Owner + CSRF + JSON | Implemented | Update Goal Endpoint |
| `DELETE` | `/api/v1/goals/{goal_id}` | Owner + CSRF + JSON | Implemented | Soft Delete Goal Endpoint |

### `graph` (5 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/graph` | Owner Session | Implemented | Get Knowledge Graph Endpoint |
| `GET` | `/api/v1/graph/backlinks/{entity_type}/{entity_id}` | Owner Session | Implemented | Get Backlinks Endpoint |
| `DELETE` | `/api/v1/graph/note-links/{source_note_id}/{target_note_id}` | Owner + CSRF + JSON | Implemented | Delete Note Link Endpoint |
| `POST` | `/api/v1/graph/relations` | Owner + CSRF + JSON | Implemented | Create Relation Endpoint |
| `DELETE` | `/api/v1/graph/relations/{relation_id}` | Owner + CSRF + JSON | Implemented | Delete Relation Endpoint |

### `health-and-auth` (6 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/auth/csrf` | Public | Implemented | Get Csrf Token |
| `POST` | `/api/v1/auth/setup` | Public | Implemented | Setup Owner Endpoint |
| `GET` | `/api/v1/auth/status` | Public | Implemented | Get Auth Status |
| `POST` | `/api/v1/auth/unlock` | Public | Implemented | Unlock Endpoint |
| `GET` | `/api/v1/health` | Public | Implemented | Health Check |
| `GET` | `/health` | Public | Implemented | Health Check |

### `imports` (4 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `POST` | `/api/v1/imports/notes` | Owner + CSRF + JSON | Implemented | Execute Markdown Import Endpoint |
| `POST` | `/api/v1/imports/notes/preview` | Owner + CSRF + JSON | Implemented | Preview Markdown Import Endpoint |
| `POST` | `/api/v1/imports/resources` | Owner + CSRF + JSON | Implemented | Execute Resource Import Endpoint |
| `POST` | `/api/v1/imports/resources/preview` | Owner + CSRF + JSON | Implemented | Preview Resource Import Endpoint |

### `inbox` (7 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/inbox` | Owner Session | Implemented | List Inbox Endpoint |
| `POST` | `/api/v1/inbox` | Owner + CSRF + JSON | Implemented | Create Inbox Endpoint |
| `POST` | `/api/v1/inbox/bulk` | Owner + CSRF + JSON | Implemented | Bulk Inbox Endpoint |
| `GET` | `/api/v1/inbox/{inbox_id}` | Owner Session | Implemented | Get Inbox Endpoint |
| `PATCH` | `/api/v1/inbox/{inbox_id}` | Owner + CSRF + JSON | Implemented | Update Inbox Endpoint |
| `DELETE` | `/api/v1/inbox/{inbox_id}` | Owner + CSRF + JSON | Implemented | Soft Delete Inbox Endpoint |
| `POST` | `/api/v1/inbox/{inbox_id}/convert` | Owner + CSRF + JSON | Implemented | Convert Inbox Endpoint |

### `learning` (20 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/learning/sessions` | Owner Session | Implemented | List Learning Sessions Endpoint |
| `POST` | `/api/v1/learning/sessions` | Owner + CSRF + JSON | Implemented | Create Learning Session Endpoint |
| `GET` | `/api/v1/learning/topics/{topic_id}` | Owner Session | Implemented | Get Learning Topic Endpoint |
| `PATCH` | `/api/v1/learning/topics/{topic_id}` | Owner + CSRF + JSON | Implemented | Update Learning Topic Endpoint |
| `DELETE` | `/api/v1/learning/topics/{topic_id}` | Owner + CSRF + JSON | Implemented | Delete Learning Topic Endpoint |
| `POST` | `/api/v1/learning/topics/{topic_id}/activities` | Owner + CSRF + JSON | Implemented | Add Learning Activity Endpoint |
| `PATCH` | `/api/v1/learning/topics/{topic_id}/activities/{activity_id}` | Owner + CSRF + JSON | Implemented | Update Learning Activity Endpoint |
| `DELETE` | `/api/v1/learning/topics/{topic_id}/activities/{activity_id}` | Owner + CSRF + JSON | Implemented | Delete Learning Activity Endpoint |
| `POST` | `/api/v1/learning/topics/{topic_id}/questions` | Owner + CSRF + JSON | Implemented | Add Practice Question Endpoint |
| `PATCH` | `/api/v1/learning/topics/{topic_id}/questions/{question_id}` | Owner + CSRF + JSON | Implemented | Update Practice Question Endpoint |
| `DELETE` | `/api/v1/learning/topics/{topic_id}/questions/{question_id}` | Owner + CSRF + JSON | Implemented | Delete Practice Question Endpoint |
| `GET` | `/api/v1/learning/tracks` | Owner Session | Implemented | List Learning Tracks Endpoint |
| `POST` | `/api/v1/learning/tracks` | Owner + CSRF + JSON | Implemented | Create Learning Track Endpoint |
| `GET` | `/api/v1/learning/tracks/{track_id}` | Owner Session | Implemented | Get Learning Track Endpoint |
| `PATCH` | `/api/v1/learning/tracks/{track_id}` | Owner + CSRF + JSON | Implemented | Update Learning Track Endpoint |
| `DELETE` | `/api/v1/learning/tracks/{track_id}` | Owner + CSRF + JSON | Implemented | Soft Delete Learning Track Endpoint |
| `POST` | `/api/v1/learning/tracks/{track_id}/modules` | Owner + CSRF + JSON | Implemented | Add Learning Module Endpoint |
| `PATCH` | `/api/v1/learning/tracks/{track_id}/modules/{module_id}` | Owner + CSRF + JSON | Implemented | Update Learning Module Endpoint |
| `DELETE` | `/api/v1/learning/tracks/{track_id}/modules/{module_id}` | Owner + CSRF + JSON | Implemented | Delete Learning Module Endpoint |
| `POST` | `/api/v1/learning/tracks/{track_id}/modules/{module_id}/topics` | Owner + CSRF + JSON | Implemented | Add Learning Topic Endpoint |

### `notes` (10 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/notes` | Owner Session | Implemented | List Notes Endpoint |
| `POST` | `/api/v1/notes` | Owner + CSRF + JSON | Implemented | Create Note Endpoint |
| `GET` | `/api/v1/notes/tree` | Owner Session | Implemented | Get Note Tree Endpoint |
| `GET` | `/api/v1/notes/{note_id}` | Owner Session | Implemented | Get Note Endpoint |
| `PATCH` | `/api/v1/notes/{note_id}` | Owner + CSRF + JSON | Implemented | Update Note Endpoint |
| `DELETE` | `/api/v1/notes/{note_id}` | Owner + CSRF + JSON | Implemented | Soft Delete Note Endpoint |
| `POST` | `/api/v1/notes/{note_id}/duplicate` | Owner + CSRF + JSON | Implemented | Duplicate Note Endpoint |
| `GET` | `/api/v1/notes/{note_id}/revisions` | Owner Session | Implemented | List Note Revisions Endpoint |
| `POST` | `/api/v1/notes/{note_id}/revisions` | Owner + CSRF + JSON | Implemented | Create Note Revision Endpoint |
| `POST` | `/api/v1/notes/{note_id}/revisions/{revision_id}/restore` | Owner + CSRF + JSON | Implemented | Restore Note Revision Endpoint |

### `pinned-items` (4 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/pinned-items` | Owner Session | Implemented | List Pinned Items Endpoint |
| `POST` | `/api/v1/pinned-items` | Owner + CSRF + JSON | Implemented | Add Pinned Item Endpoint |
| `PUT` | `/api/v1/pinned-items/reorder` | Owner + CSRF + JSON | Implemented | Reorder Pinned Items Endpoint |
| `DELETE` | `/api/v1/pinned-items/{entity_type}/{entity_id}` | Owner + CSRF + JSON | Implemented | Remove Pinned Item Endpoint |

### `preferences` (3 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/preferences` | Owner Session | Implemented | Get Preferences Endpoint |
| `PUT` | `/api/v1/preferences` | Owner + CSRF + JSON | Implemented | Put Preferences Endpoint |
| `PATCH` | `/api/v1/preferences` | Owner + CSRF + JSON | Implemented | Patch Preferences Endpoint |

### `projects` (13 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/projects` | Owner Session | Implemented | List Projects Endpoint |
| `POST` | `/api/v1/projects` | Owner + CSRF + JSON | Implemented | Create Project Endpoint |
| `GET` | `/api/v1/projects/{project_id}` | Owner Session | Implemented | Get Project Endpoint |
| `PATCH` | `/api/v1/projects/{project_id}` | Owner + CSRF + JSON | Implemented | Update Project Endpoint |
| `DELETE` | `/api/v1/projects/{project_id}` | Owner + CSRF + JSON | Implemented | Soft Delete Project Endpoint |
| `POST` | `/api/v1/projects/{project_id}/experiments` | Owner + CSRF + JSON | Implemented | Add Project Experiment Endpoint |
| `PATCH` | `/api/v1/projects/{project_id}/experiments/{experiment_id}` | Owner + CSRF + JSON | Implemented | Update Project Experiment Endpoint |
| `DELETE` | `/api/v1/projects/{project_id}/experiments/{experiment_id}` | Owner + CSRF + JSON | Implemented | Delete Project Experiment Endpoint |
| `POST` | `/api/v1/projects/{project_id}/logs` | Owner + CSRF + JSON | Implemented | Add Project Log Endpoint |
| `DELETE` | `/api/v1/projects/{project_id}/logs/{log_id}` | Owner + CSRF + JSON | Implemented | Delete Project Log Endpoint |
| `POST` | `/api/v1/projects/{project_id}/milestones` | Owner + CSRF + JSON | Implemented | Add Project Milestone Endpoint |
| `PATCH` | `/api/v1/projects/{project_id}/milestones/{milestone_id}` | Owner + CSRF + JSON | Implemented | Update Project Milestone Endpoint |
| `DELETE` | `/api/v1/projects/{project_id}/milestones/{milestone_id}` | Owner + CSRF + JSON | Implemented | Delete Project Milestone Endpoint |

### `resources` (7 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/resources` | Owner Session | Implemented | List Resources Endpoint |
| `POST` | `/api/v1/resources` | Owner + CSRF + JSON | Implemented | Create Resource Endpoint |
| `POST` | `/api/v1/resources/bulk` | Owner + CSRF + JSON | Implemented | Bulk Resources Endpoint |
| `POST` | `/api/v1/resources/classify-url` | Owner + CSRF + JSON | Implemented | Classify Url Endpoint |
| `GET` | `/api/v1/resources/{resource_id}` | Owner Session | Implemented | Get Resource Endpoint |
| `PATCH` | `/api/v1/resources/{resource_id}` | Owner + CSRF + JSON | Implemented | Update Resource Endpoint |
| `DELETE` | `/api/v1/resources/{resource_id}` | Owner + CSRF + JSON | Implemented | Soft Delete Resource Endpoint |

### `reviews` (2 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/reviews/{period_type}/{period_key}` | Owner Session | Implemented | Get Review Endpoint |
| `PUT` | `/api/v1/reviews/{period_type}/{period_key}` | Owner + CSRF + JSON | Implemented | Upsert Review Endpoint |

### `revisions` (3 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/revisions/queue` | Owner Session | Implemented | Get Revision Queue Endpoint |
| `POST` | `/api/v1/revisions/{topic_id}/attempts` | Owner + CSRF + JSON | Implemented | Record Revision Attempt Endpoint |
| `PATCH` | `/api/v1/revisions/{topic_id}/schedule` | Owner + CSRF + JSON | Implemented | Update Revision Schedule Endpoint |

### `saved-views` (4 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/saved-views` | Owner Session | Implemented | List Saved Views Endpoint |
| `POST` | `/api/v1/saved-views` | Owner + CSRF + JSON | Implemented | Create Saved View Endpoint |
| `PATCH` | `/api/v1/saved-views/{view_id}` | Owner + CSRF + JSON | Implemented | Update Saved View Endpoint |
| `DELETE` | `/api/v1/saved-views/{view_id}` | Owner + CSRF + JSON | Implemented | Delete Saved View Endpoint |

### `scratchpad` (3 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/scratchpad` | Owner Session | Implemented | Get Scratchpad Endpoint |
| `PUT` | `/api/v1/scratchpad` | Owner + CSRF + JSON | Implemented | Put Scratchpad Endpoint |
| `POST` | `/api/v1/scratchpad/convert` | Owner + CSRF + JSON | Implemented | Convert Scratchpad Endpoint |

### `search` (1 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/search` | Owner Session | Implemented | Global Search Endpoint |

### `skills` (1 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/skills/summary` | Owner Session | Implemented | Get Skills Summary Endpoint |

### `tags` (4 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/tags` | Owner Session | Implemented | List Tags Endpoint |
| `POST` | `/api/v1/tags` | Owner + CSRF + JSON | Implemented | Create Tag Endpoint |
| `PATCH` | `/api/v1/tags/{tag_id}` | Owner + CSRF + JSON | Implemented | Update Tag Endpoint |
| `DELETE` | `/api/v1/tags/{tag_id}` | Owner + CSRF + JSON | Implemented | Delete Tag Endpoint |

### `tasks` (7 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/tasks` | Owner Session | Implemented | List Tasks Endpoint |
| `POST` | `/api/v1/tasks` | Owner + CSRF + JSON | Implemented | Create Task Endpoint |
| `GET` | `/api/v1/tasks/kanban` | Owner Session | Implemented | Get Task Kanban Endpoint |
| `POST` | `/api/v1/tasks/recurrence-check` | Owner + CSRF + JSON | Implemented | Run Recurrence Check Endpoint |
| `GET` | `/api/v1/tasks/{task_id}` | Owner Session | Implemented | Get Task Endpoint |
| `PATCH` | `/api/v1/tasks/{task_id}` | Owner + CSRF + JSON | Implemented | Update Task Endpoint |
| `DELETE` | `/api/v1/tasks/{task_id}` | Owner + CSRF + JSON | Implemented | Soft Delete Task Endpoint |

### `trash` (4 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/trash` | Owner Session | Implemented | List Trash Endpoint |
| `POST` | `/api/v1/trash/empty` | Owner + CSRF + JSON | Implemented | Empty Trash Endpoint |
| `DELETE` | `/api/v1/trash/{entity_type}/{entity_id}` | Owner + CSRF + JSON | Implemented | Permanently Delete Entity Endpoint |
| `POST` | `/api/v1/trash/{entity_type}/{entity_id}/restore` | Owner + CSRF + JSON | Implemented | Restore Entity Endpoint |

### `workspace` (2 operations)

| Method | Path | Access Control | Status | Summary |
|---|---|---|---|---|
| `GET` | `/api/v1/workspace/meta` | Owner Session | Implemented | Get Workspace Meta Endpoint |
| `GET` | `/api/v1/workspace/snapshot` | Owner Session | Implemented | Get Workspace Snapshot Endpoint |
