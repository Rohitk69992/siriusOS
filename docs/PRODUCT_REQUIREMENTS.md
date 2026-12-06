# SiriusOS — Product Requirements (Phase 1 Frontend)

## 1. Product Vision & Scope

SiriusOS is a private, single-owner personal knowledge and productivity operating system combining structured curation, connected note-taking, project/task execution, skill mastery, and analytical review.

**Core Workflow:** `Capture → Organize → Learn → Execute → Review`

## 2. Phase 1 Functional Scope

1. **Owner Access Preview**: Minimal passcode entry (`sirius-demo`), password visibility toggle, simulated route guard, logout action.
2. **Command Centre (Home)**: Personalized greeting, Today's priorities (up to 3 pinned + scheduled + overdue), Continue Where You Left Off, Recently Captured Resources, Upcoming Schedule, Derived Progress Summary, Widget customization.
3. **Inbox**: Universal capture via text, multi-URL paste, clipboard paste, multi-file drag-and-drop, duplicate detection, bulk triage to Knowledge Vault / Notes / Tasks, undoable deletion.
4. **Knowledge Vault**: 4 views (Compact List, Table, Gallery, Kanban), nested collections with cycle guards, multi-facet filtering & sorting, saved custom views, detail annotations, CSV/Markdown/Print exports.
5. **Notes & Documents**: Rich Tiptap block editor with slash commands, syntax-highlighted code blocks, KaTeX equations, tables, checklists, collapsible sections, `[[wiki-link]]` page creation/linking, live outline, revision snapshots, Markdown export, bidirectional backlinks.
6. **Knowledge Graph**: Interactive SVG graph of stored relationships across Notes, Resources, Projects, Tasks, Topics, and Goals with zoom, pan, type filtering, local neighborhood isolation, and search.
7. **Digital Library**: Real binary file uploads stored in IndexedDB, SHA-256 deduplication, PDF.js canvas viewer (page turn, zoom, fit-width, text search, last-read-page tracking, scanned-PDF notice), image/text/Markdown inline preview, original file downloads.
8. **Custom Databases**: 11 property types, 6 editable templates, Table/Gallery/Board views, inline editing, sorting, column reordering, destructive property deletion confirmation.
9. **Tasks & Projects**: Linear-style tasks with subtasks, cycle-checked dependencies, recurrence evaluation, Kanban board (`dnd-kit` + accessible select), bulk actions; 9-tab Project Workspaces with derived progress.
10. **Learning OS, Revision Centre, Skills & Goals**: Track → Module → Topic → Activity hierarchy, separate completion vs Competency Levels 0–5, session logs, deterministic spaced-repetition queue with user-authored practice Q&A, derived Skills Matrix, hierarchical Goals & Roadmaps.
11. **Calendar & Focus Sessions**: Month/Week/Day calendar unifying module items without duplication (`Asia/Kolkata` timezone-safe dates); timestamp-accurate Focus timer with session history.
12. **Analytics, Reviews, Settings, Storage & Trash**: Real Recharts metrics, Weekly/Monthly reviews, Midnight Dark / Light / System themes, keyboard shortcut customization, Phase 2 Security Design Preview, multi-format imports, portable `.zip` backup/restore, centralized Trash.
