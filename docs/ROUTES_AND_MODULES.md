# SiriusOS — Routes and Modules Inventory

The [router](../src/app/Router.tsx) redirects locked tabs to `/login`. “Guarded” means a client-side demonstration check only. Settings and storage subroutes open the indicated tab directly.

| Route | Module | Protection | Notes |
|---|---|---|---|
| `/login` | Owner Access Preview | Public only | Built-in demonstration passcode |
| `/` | Home | Guarded | Customizable workspace and adaptive utility rail |
| `/inbox` | Universal Inbox | Guarded | URL, multi-URL, file drop, bulk triage |
| `/today` | Today Focus View | Guarded | Daily tasks, events, due revisions |
| `/favorites` | Favorites | Guarded | Starred records across modules |
| `/activity` | Recent Activity | Guarded | Recent local activity feed |
| `/knowledge/vault` | Knowledge Vault | Guarded | List, Table, Gallery, Kanban, Collections |
| `/knowledge/vault/:resourceId` | Resource Detail | Guarded | Full annotations & backlinks |
| `/knowledge/notes` | Notes & Documents | Guarded | Nested pages + Tiptap editor |
| `/knowledge/notes/:noteId` | Specific Note Page | Guarded | Direct UUID deep link |
| `/knowledge/library` | Digital Library | Guarded | IndexedDB files + PDF.js viewer |
| `/knowledge/graph` | Knowledge Graph | Guarded | SVG graph, optional WebGL 3D view and neighborhood filter |
| `/knowledge/databases` | Custom Databases | Guarded | Templates, Table/Gallery/Board views |
| `/execution/tasks` | Task Management | Guarded | Eight views including Kanban Board and Recurring |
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
| `/system/settings/appearance` | Appearance | Guarded | Theme, text scale, density and motion |
| `/system/settings/preferences` | Workspace Preferences | Guarded | Owner name, time zone and revision intervals |
| `/system/settings/shortcuts` | Keyboard Shortcuts | Guarded | Edit shortcut bindings |
| `/system/settings/security` | Security Preview | Guarded | Mock controls for future backend features |
| `/system/storage` | Storage & Backup | Guarded | Storage estimates, record counts and workspace controls |
| `/system/import-export` | Import & Export | Guarded | Resource and note imports, metadata JSON export |
| `/system/backup` | Backup & Restore | Guarded | ZIP export, replacement and merge |
| `/system/trash` | Trash | Guarded | Soft-delete recovery & permanent delete |
