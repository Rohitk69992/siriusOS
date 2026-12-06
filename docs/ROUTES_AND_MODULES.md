# SiriusOS — Routes and Modules Inventory

| Route | Module | Protection | Notes |
|---|---|---|---|
| `/login` | Owner Access Preview | Public only | Demo passcode `sirius-demo` |
| `/` | Home Command Centre | Guarded | Customizable widgets |
| `/inbox` | Universal Inbox | Guarded | URL, multi-URL, file drop, bulk triage |
| `/today` | Today Focus View | Guarded | Daily tasks, events, due revisions |
| `/favorites` | Favorites | Guarded | Starred records across modules |
| `/activity` | Recent Activity | Guarded | Local chronological audit log |
| `/knowledge/vault` | Knowledge Vault | Guarded | List, Table, Gallery, Kanban, Collections |
| `/knowledge/vault/:resourceId` | Resource Detail | Guarded | Full annotations & backlinks |
| `/knowledge/notes` | Notes & Documents | Guarded | Nested pages + Tiptap editor |
| `/knowledge/notes/:noteId` | Specific Note Page | Guarded | Direct UUID deep link |
| `/knowledge/library` | Digital Library | Guarded | IndexedDB files + PDF.js viewer |
| `/knowledge/graph` | Knowledge Graph | Guarded | Interactive SVG relationship graph |
| `/knowledge/databases` | Custom Databases | Guarded | Templates, Table/Gallery/Board views |
| `/execution/tasks` | Task Management | Guarded | 8 task views + Kanban + Recurrence |
| `/execution/projects` | Projects Directory | Guarded | Software, Research, Academic, Personal |
| `/execution/projects/:projectId` | Project Workspace | Guarded | 9 specialized workspace tabs |
| `/execution/calendar` | Calendar | Guarded | Month, Week, Day views |
| `/execution/focus` | Focus Sessions | Guarded | Timestamp timer + history |
| `/learning` | Learning OS | Guarded | Tracks, Modules, Topics, Competency |
| `/learning/revision` | Revision Centre | Guarded | Spaced repetition & Q&A flashcards |
| `/learning/skills` | Skills Matrix | Guarded | Derived from Learning OS competencies |
| `/learning/goals` | Goals & Roadmaps | Guarded | Long-term through Weekly hierarchy |
| `/insights/analytics` | Analytics | Guarded | Derived metrics & Recharts visualizations |
| `/insights/review/weekly` | Weekly Review | Guarded | Period metrics + reflection notes |
| `/insights/review/monthly` | Monthly Review | Guarded | Period metrics + reflection notes |
| `/system/settings` | Settings | Guarded | Appearance, Preferences, Shortcuts, Security Preview |
| `/system/storage` | Storage & Data | Guarded | Diagnostics, Demo controls, Import/Export, ZIP Backup |
| `/system/trash` | Trash | Guarded | Soft-delete recovery & permanent delete |
