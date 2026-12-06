# SiriusOS — Domain Data Models

All primary entities extend `BaseEntity` (`id: UUID`, `createdAt`, `updatedAt`, `archivedAt?`, `deletedAt?`, `isDemo?`) defined in `src/types/domain.ts`.

## Core Entities & Relationships

- **InboxItem**: Transient capture items (`url | note | task_idea | file_ref | text`) linking optionally to `attachmentId` or `convertedTo` target.
- **Resource**: Saved URL (`normalizedUrl` for conservative deduplication), `sourcePlatform`, `contentType`, `collectionId`, `tagIds[]`, `status`, `priority`, `relatedNoteIds[]`, `relatedTaskIds[]`, `relatedProjectIds[]`, `relatedTopicIds[]`, `attachmentIds[]`.
- **Collection**: Hierarchical folder (`parentId` cycle-checked) with `favorite` and `sortOrder`.
- **Note**: Nested page (`parentId` cycle-checked) storing sanitized `contentHtml`, `plainText`, `revisions[]`, and UUID-keyed links (`linkedNoteIds[]`, `linkedResourceIds[]`, `linkedProjectIds[]`, `linkedTopicIds[]`, `attachmentIds[]`).
- **Attachment**: Digital Library file metadata (`name`, `mimeType`, `sizeBytes`, `fileKind`, `contentHash` SHA-256, `lastReadPage`, `totalPages`, `readingProgressPct`). Binary data lives separately in IndexedDB `blobs` store keyed by `attachment.id`.
- **Task**: Execution item with `status`, `priority`, `YYYY-MM-DD` date-only `dueDate`/`scheduledDate`, `subtasks[]`, cycle-checked `dependencyIds[]`, `recurrence`, and links to `projectId`, `goalId`, `learningTopicId`, `resourceIds[]`, `noteIds[]`.
- **Project**: Workspace with `category`, `status`, `progressMode` (`tasks | milestones | manual`), `milestones[]`, `logs[]`, `experiments[]`.
- **LearningTrack → LearningModule → LearningTopic → LearningActivity**: Tracks topic `completed` separately from `competencyLevel` (`0–5`), `practiceQuestions[]`, `revisionHistory[]`, and `nextRevisionDate`.
- **LearningSession & FocusSession**: Timestamped study/focus blocks linked to tracks, topics, and tasks.
- **Goal**: Hierarchical objectives (`long_term | yearly | quarterly | monthly | weekly`) linking `projectIds[]`, `trackIds[]`, and `milestones[]`.
- **CustomDatabase**: User-editable schema (`properties[]`), `records[]`, and `views[]`.
- **CalendarEvent & ActivityRecord & SavedCustomView**: Local scheduling, chronological audit log, and saved filter views.
