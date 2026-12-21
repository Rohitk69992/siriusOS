import { useQuery } from '@tanstack/react-query';
import { serverMode } from '@/services/workspace';
import { request } from '@/services/workspaceApi';
import { useEffect, useMemo, useRef, useState } from 'react';
import { EditorContent, useEditor } from '@tiptap/react';
import { Node as TiptapNode, mergeAttributes } from '@tiptap/core';
import StarterKit from '@tiptap/starter-kit';
import CodeBlockLowlight from '@tiptap/extension-code-block-lowlight';
import Image from '@tiptap/extension-image';
import Link from '@tiptap/extension-link';
import Mathematics from '@tiptap/extension-mathematics';
import Placeholder from '@tiptap/extension-placeholder';
import { TableKit } from '@tiptap/extension-table';
import TaskItem from '@tiptap/extension-task-item';
import TaskList from '@tiptap/extension-task-list';
import { common, createLowlight } from 'lowlight';
import {
  Bold,
  CheckSquare,
  ChevronRight,
  Code2,
  Heading1,
  Heading2,
  Heading3,
  Italic,
  Link2,
  List,
  ListOrdered,
  Maximize2,
  Minimize2,
  Minus,
  Quote,
  Redo2,
  Sigma,
  Sparkles,
  Table as TableIcon,
  Undo2,
} from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Dialog } from '@/components/ui/Dialog';
import { Input } from '@/components/ui/Input';
import type { Note } from '@/types/domain';
import { sanitizeRichHtml } from '@/utils/sanitize';

const lowlight = createLowlight(common);

const WikiCapableLink = Link.extend({
  addAttributes() {
    return {
      ...this.parent?.(),
      'data-wiki-link': { default: null },
      'data-note-id': { default: null },
    };
  },
});

const CollapsibleDetails = TiptapNode.create({
  name: 'collapsibleDetails',
  group: 'block',
  content: 'block+',
  defining: true,
  addAttributes() {
    return {
      summary: {
        default: 'Collapsible Section',
      },
    };
  },
  parseHTML() {
    return [
      {
        tag: 'details',
        getAttrs: (el) => {
          const summaryEl = (el as HTMLElement).querySelector('summary');
          return { summary: summaryEl?.textContent || 'Collapsible Section' };
        },
      },
    ];
  },
  renderHTML({ HTMLAttributes, node }) {
    return [
      'details',
      mergeAttributes(HTMLAttributes, {
        open: 'true',
        class:
          'rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-subtle)] px-3 py-2 my-2',
      }),
      ['summary', { class: 'cursor-pointer font-medium text-[var(--text-primary)] select-none' }, node.attrs.summary],
      ['div', { class: 'pt-2' }, 0],
    ];
  },
});

export interface HeadingOutlineItem {
  id: string;
  level: number;
  text: string;
}

export function NoteEditor({
  note,
  allNotes,
  onSaveContent,
  onDraft,
  onCreateLinkedNote,
  onNavigateNote,
  fullScreen,
  onToggleFullScreen,
  onOutlineChange,
}: {
  note: Note;
  allNotes: Note[];
  onSaveContent: (html: string) => void;
  onDraft?: (html:string)=>void;
  onCreateLinkedNote: (title: string) => Promise<Note>;
  onNavigateNote: (noteId: string) => void;
  fullScreen: boolean;
  onToggleFullScreen: () => void;
  onOutlineChange?: (items: HeadingOutlineItem[]) => void;
}) {
  const [slashOpen, setSlashOpen] = useState(false);
  const [slashFilter, setSlashFilter] = useState('');
  const [wikiOpen, setWikiOpen] = useState(false);
  const [wikiQuery, setWikiQuery] = useState('');
  const [mathModalOpen, setMathModalOpen] = useState(false);
  const [mathLatex, setMathLatex] = useState('E = mc^2');
  const [mathBlockMode, setMathBlockMode] = useState(true);

  const pending = useRef<(() => void) | null>(null);
  const saveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const currentNoteIdRef = useRef(note.id);
  const initialOutlineEmittedRef = useRef(false);
  const onNavigateNoteRef = useRef(onNavigateNote);
  onNavigateNoteRef.current = onNavigateNote;

  const extensions = useMemo(
    () => [
      StarterKit.configure({
        codeBlock: false,
        link: false,
      }),
      CodeBlockLowlight.configure({ lowlight }),
      TaskList,
      TaskItem.configure({ nested: true }),
      TableKit.configure({ table: { resizable: false } }),
      Image,
      Mathematics.configure({
        katexOptions: { throwOnError: false, trust: false, maxExpand: 1000, maxSize: 20 },
      }),
      WikiCapableLink.configure({
        openOnClick: false,
        HTMLAttributes: {
          rel: 'noopener noreferrer',
        },
      }),
      CollapsibleDetails,
      Placeholder.configure({
        placeholder: 'Write here, type "/" for blocks, or "[[" to reference another note…',
      }),
    ],
    [],
  );

  const editorProps = useMemo(
    () => ({
      attributes: {
        class: 'sirius-editor min-h-[440px] py-2',
        'aria-label': 'Note document editor',
      },
      transformPastedHTML(html: string) {
        return sanitizeRichHtml(html);
      },
      handleClick(_view: unknown, _pos: number, event: MouseEvent) {
        const target = event.target as HTMLElement | null;
        const linkEl = target?.closest('a[data-note-id]') as HTMLAnchorElement | null;
        if (linkEl) {
          event.preventDefault();
          const targetId = linkEl.getAttribute('data-note-id');
          if (targetId) onNavigateNoteRef.current(targetId);
          return true;
        }
        return false;
      },
    }),
    [],
  );

  const editor = useEditor({
    extensions,
    content: note.contentHtml || '<p></p>',
    editorProps,
    onUpdate({ editor: ed }) {
      const html = ed.getHTML();
      if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
      onDraft?.(html);
      pending.current = () => onSaveContent(html);
      saveTimerRef.current = setTimeout(() => {
        const save = pending.current;
        pending.current = null;
        save?.();
      }, 450);

      // Update outline
      if (onOutlineChange) {
        const headings: HeadingOutlineItem[] = [];
        ed.state.doc.descendants((node, pos) => {
          if (node.type.name === 'heading') {
            headings.push({
              id: `h-${pos}`,
              level: Number(node.attrs.level ?? 1),
              text: node.textContent || 'Untitled section',
            });
          }
        });
        onOutlineChange(headings);
      }

      // Detect slash '/' or wiki '[[' trigger in current textblock
      const { from } = ed.state.selection;
      const textBefore = ed.state.doc.textBetween(Math.max(0, from - 40), from, '\n');
      const wikiMatch = /\[\[([^\]]*)$/.exec(textBefore);
      if (wikiMatch) {
        setWikiOpen(true);
        setWikiQuery(wikiMatch[1]);
        setSlashOpen(false);
        return;
      } else if (wikiOpen) {
        setWikiOpen(false);
      }

      const slashMatch = /(?:^|\s)\/([a-zA-Z0-9 ]*)$/.exec(textBefore);
      if (slashMatch) {
        setSlashOpen(true);
        setSlashFilter(slashMatch[1].trim().toLowerCase());
      } else if (slashOpen) {
        setSlashOpen(false);
      }
    },
  });

  // Sync editor contents when switching notes & emit initial outline cleanly
  useEffect(() => {
    if (!editor) return;
    const emitOutline = () => {
      if (!onOutlineChange) return;
      const headings: HeadingOutlineItem[] = [];
      editor.state.doc.descendants((node, pos) => {
        if (node.type.name === 'heading') {
          headings.push({
            id: `h-${pos}`,
            level: Number(node.attrs.level ?? 1),
            text: node.textContent || 'Untitled section',
          });
        }
      });
      onOutlineChange(headings);
    };

    if (currentNoteIdRef.current !== note.id) {
      currentNoteIdRef.current = note.id;
      if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
      editor.commands.setContent(note.contentHtml || '<p></p>', { emitUpdate: false });
      emitOutline();
    } else if (!initialOutlineEmittedRef.current) {
      initialOutlineEmittedRef.current = true;
      emitOutline();
    }
  }, [editor, note.id, note.contentHtml, onOutlineChange]);

  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (pending.current) event.preventDefault();
    };
    window.addEventListener('beforeunload', warn);
    return () => {
      window.removeEventListener('beforeunload', warn);
      if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
      const save = pending.current;
      pending.current = null;
      save?.();
    };
  }, []);

  const clearTriggerPattern = (pattern: RegExp) => {
    if (!editor) return;
    const { from } = editor.state.selection;
    const lookback = Math.max(0, from - 40);
    const textBefore = editor.state.doc.textBetween(lookback, from, '\n');
    const match = pattern.exec(textBefore);
    if (match) {
      const startPos = from - match[0].length + (match[0].startsWith(' ') ? 1 : 0);
      editor.chain().focus().deleteRange({ from: startPos, to: from }).run();
    }
  };

  const insertWikiLink = (targetNote: Note, clearBrackets = true) => {
    if (!editor) return;
    if (clearBrackets) clearTriggerPattern(/\[\[([^\]]*)$/);
    if (editor.isActive('codeBlock')) {
      editor.chain().focus().exitCode().run();
    }
    editor
      .chain()
      .focus()
      .insertContent({
        type: 'text',
        text: targetNote.title || 'Untitled note',
        marks: [
          {
            type: 'link',
            attrs: {
              href: `#note-${targetNote.id}`,
              'data-wiki-link': 'true',
              'data-note-id': targetNote.id,
            },
          },
        ],
      })
      .insertContent(' ')
      .run();
    setWikiOpen(false);
    setWikiQuery('');
    pending.current = null;
    onSaveContent(editor.getHTML());
  };

  const slashCommands = useMemo(() => {
    if (!editor) return [];
    const runWithClean = (fn: () => void) => {
      clearTriggerPattern(/(?:^|\s)\/([a-zA-Z0-9 ]*)$/);
      fn();
      setSlashOpen(false);
    };

    return [
      {
        id: 'h1',
        label: 'Heading 1',
        keywords: 'h1 heading title',
        run: () => runWithClean(() => editor.chain().focus().toggleHeading({ level: 1 }).run()),
      },
      {
        id: 'h2',
        label: 'Heading 2',
        keywords: 'h2 heading section',
        run: () => runWithClean(() => editor.chain().focus().toggleHeading({ level: 2 }).run()),
      },
      {
        id: 'h3',
        label: 'Heading 3',
        keywords: 'h3 heading subsection',
        run: () => runWithClean(() => editor.chain().focus().toggleHeading({ level: 3 }).run()),
      },
      {
        id: 'bullet',
        label: 'Bullet List',
        keywords: 'ul bullet list',
        run: () => runWithClean(() => editor.chain().focus().toggleBulletList().run()),
      },
      {
        id: 'ordered',
        label: 'Ordered List',
        keywords: 'ol numbered ordered',
        run: () => runWithClean(() => editor.chain().focus().toggleOrderedList().run()),
      },
      {
        id: 'todo',
        label: 'Checklist / To-Do',
        keywords: 'todo checklist task',
        run: () => runWithClean(() => editor.chain().focus().toggleTaskList().run()),
      },
      {
        id: 'quote',
        label: 'Quote / Callout',
        keywords: 'quote callout blockquote',
        run: () => runWithClean(() => editor.chain().focus().toggleBlockquote().run()),
      },
      {
        id: 'code',
        label: 'Code Block',
        keywords: 'code pre snippet',
        run: () => runWithClean(() => editor.chain().focus().toggleCodeBlock().run()),
      },
      {
        id: 'math',
        label: 'Math Equation (KaTeX)',
        keywords: 'math latex katex equation',
        run: () =>
          runWithClean(() => {
            setMathLatex('\\nabla_{\\theta} \\mathcal{L}(\\theta)');
            setMathBlockMode(true);
            setMathModalOpen(true);
          }),
      },
      {
        id: 'table',
        label: 'Table (3x3)',
        keywords: 'table grid',
        run: () =>
          runWithClean(() =>
            editor.chain().focus().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run(),
          ),
      },
      {
        id: 'toggle',
        label: 'Collapsible Section',
        keywords: 'toggle details collapsible',
        run: () =>
          runWithClean(() =>
            editor
              .chain()
              .focus()
              .insertContent({
                type: 'collapsibleDetails',
                attrs: { summary: 'Collapsible Notes' },
                content: [{ type: 'paragraph', content: [{ type: 'text', text: 'Details inside toggle…' }] }],
              })
              .run(),
          ),
      },
      {
        id: 'divider',
        label: 'Divider',
        keywords: 'hr divider line',
        run: () => runWithClean(() => editor.chain().focus().setHorizontalRule().run()),
      },
      {
        id: 'wikilink',
        label: 'Internal Page Link [[',
        keywords: 'link page wiki reference',
        run: () => {
          clearTriggerPattern(/(?:^|\s)\/([a-zA-Z0-9 ]*)$/);
          setSlashOpen(false);
          setWikiOpen(true);
          setWikiQuery('');
        },
      },
    ].filter(
      (cmd) =>
        !slashFilter ||
        cmd.label.toLowerCase().includes(slashFilter) ||
        cmd.keywords.includes(slashFilter),
    );
  }, [editor, slashFilter]);

  const matches = useQuery({
    queryKey:['server','wiki',wikiQuery], enabled:serverMode && wikiOpen, retry:false, gcTime:0,
    queryFn:({signal}) => request<{items:Note[]}>('notes?limit=100&search=' + encodeURIComponent(wikiQuery.slice(0,200)), {signal}),
  });
  const matchingNotes = useMemo(() => {
    const q = wikiQuery.trim().toLowerCase();
    return (serverMode ? matches.data?.items ?? [] : allNotes)
      .filter((n) => !n.deletedAt && n.id !== note.id)
      .filter((n) => !q || (n.title || '').toLowerCase().includes(q))
      .slice(0, 8);
  }, [allNotes, matches.data, wikiQuery, note.id]);

  if (!editor) return null;

  return (
    <div className="relative space-y-3">
      {/* Compact Celestial formatting ribbon */}
      <div
        role="toolbar"
        aria-label="Document formatting toolbar"
        className="flex flex-wrap items-center gap-0.5 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-elevated)]/95 px-2 py-1.5 sticky top-0 z-10 shadow-[var(--shadow-sm)]"
      >
        <ToolbarBtn
          label="Undo"
          onClick={() => editor.chain().focus().undo().run()}
          icon={<Undo2 className="w-3.5 h-3.5" />}
        />
        <ToolbarBtn
          label="Redo"
          onClick={() => editor.chain().focus().redo().run()}
          icon={<Redo2 className="w-3.5 h-3.5" />}
        />
        <span className="mx-1 h-4 w-[1px] bg-[var(--border-primary)]" />
        <ToolbarBtn
          label="Bold"
          active={editor.isActive('bold')}
          onClick={() => editor.chain().focus().toggleBold().run()}
          icon={<Bold className="w-3.5 h-3.5" />}
        />
        <ToolbarBtn
          label="Italic"
          active={editor.isActive('italic')}
          onClick={() => editor.chain().focus().toggleItalic().run()}
          icon={<Italic className="w-3.5 h-3.5" />}
        />
        <ToolbarBtn
          label="Inline Code"
          active={editor.isActive('code')}
          onClick={() => editor.chain().focus().toggleCode().run()}
          icon={<Code2 className="w-3.5 h-3.5" />}
        />
        <span className="mx-1 h-4 w-[1px] bg-[var(--border-primary)]" />
        <ToolbarBtn
          label="Heading 1"
          active={editor.isActive('heading', { level: 1 })}
          onClick={() => editor.chain().focus().toggleHeading({ level: 1 }).run()}
          icon={<Heading1 className="w-3.5 h-3.5" />}
        />
        <ToolbarBtn
          label="Heading 2"
          active={editor.isActive('heading', { level: 2 })}
          onClick={() => editor.chain().focus().toggleHeading({ level: 2 }).run()}
          icon={<Heading2 className="w-3.5 h-3.5" />}
        />
        <ToolbarBtn
          label="Heading 3"
          active={editor.isActive('heading', { level: 3 })}
          onClick={() => editor.chain().focus().toggleHeading({ level: 3 }).run()}
          icon={<Heading3 className="w-3.5 h-3.5" />}
        />
        <span className="mx-1 h-4 w-[1px] bg-[var(--border-primary)]" />
        <ToolbarBtn
          label="Bullet List"
          active={editor.isActive('bulletList')}
          onClick={() => editor.chain().focus().toggleBulletList().run()}
          icon={<List className="w-3.5 h-3.5" />}
        />
        <ToolbarBtn
          label="Ordered List"
          active={editor.isActive('orderedList')}
          onClick={() => editor.chain().focus().toggleOrderedList().run()}
          icon={<ListOrdered className="w-3.5 h-3.5" />}
        />
        <ToolbarBtn
          label="Checklist"
          active={editor.isActive('taskList')}
          onClick={() => editor.chain().focus().toggleTaskList().run()}
          icon={<CheckSquare className="w-3.5 h-3.5" />}
        />
        <ToolbarBtn
          label="Quote"
          active={editor.isActive('blockquote')}
          onClick={() => editor.chain().focus().toggleBlockquote().run()}
          icon={<Quote className="w-3.5 h-3.5" />}
        />
        <ToolbarBtn
          label="Code Block"
          active={editor.isActive('codeBlock')}
          onClick={() => editor.chain().focus().toggleCodeBlock().run()}
          icon={<Sparkles className="w-3.5 h-3.5" />}
        />
        <ToolbarBtn
          label="Insert Table"
          onClick={() =>
            editor.chain().focus().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run()
          }
          icon={<TableIcon className="w-3.5 h-3.5" />}
        />
        <ToolbarBtn
          label="Insert Equation"
          onClick={() => setMathModalOpen(true)}
          icon={<Sigma className="w-3.5 h-3.5" />}
        />
        <ToolbarBtn
          label="Insert Collapsible Toggle"
          onClick={() =>
            editor
              .chain()
              .focus()
              .insertContent({
                type: 'collapsibleDetails',
                attrs: { summary: 'Collapsible Section' },
                content: [{ type: 'paragraph', content: [{ type: 'text', text: 'Write collapsible details here…' }] }],
              })
              .run()
          }
          icon={<ChevronRight className="w-3.5 h-3.5" />}
        />
        <ToolbarBtn
          label="Divider"
          onClick={() => editor.chain().focus().setHorizontalRule().run()}
          icon={<Minus className="w-3.5 h-3.5" />}
        />
        <ToolbarBtn
          label="Link Internal Page ([["
          onClick={() => {
            setWikiOpen(true);
            setWikiQuery('');
          }}
          icon={<Link2 className="w-3.5 h-3.5" />}
        />
        <div className="ml-auto">
          <ToolbarBtn
            label={fullScreen ? 'Exit full-screen writing' : 'Full-screen writing mode'}
            onClick={onToggleFullScreen}
            icon={fullScreen ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
          />
        </div>
      </div>

      {/* Slash Command Floating Menu */}
      {slashOpen && slashCommands.length > 0 && (
        <div
          role="listbox"
          aria-label="Slash commands"
          className="rounded-[8px] border border-[var(--border-primary)] bg-[var(--bg-elevated)] p-1.5 shadow-[var(--shadow-md)] w-64 z-20"
        >
          <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
            Insert Block
          </div>
          {slashCommands.map((cmd) => (
            <button
              key={cmd.id}
              type="button"
              onClick={cmd.run}
              className="block w-full rounded-[5px] px-2.5 py-1.5 text-left text-xs text-[var(--text-primary)] hover:bg-[var(--accent-soft)] hover:text-[var(--accent-primary)] cursor-pointer"
            >
              {cmd.label}
            </button>
          ))}
        </div>
      )}

      {/* Wiki-Link [[ Popover */}
      {wikiOpen && (
        <div
          aria-label="Insert internal page link"
          className="rounded-[8px] border border-[var(--accent-border)] bg-[var(--bg-elevated)] p-2.5 shadow-[var(--shadow-md)] w-80 space-y-2 z-20"
        >
          <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-primary)]">
            <span>Link Page ([[...]])</span>
            <button
              type="button"
              onClick={() => setWikiOpen(false)}
              className="text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              Close
            </button>
          </div>
          <Input
            placeholder="Search or create page..."
            value={wikiQuery}
            onChange={(e) => setWikiQuery(e.target.value)}
            autoFocus
          />
          <div className="max-h-44 overflow-y-auto space-y-1">
            {matchingNotes.map((n) => (
              <button
                key={n.id}
                type="button"
                onClick={() => insertWikiLink(n, true)}
                className="block w-full rounded-[5px] px-2 py-1.5 text-left text-xs text-[var(--text-primary)] hover:bg-[var(--accent-soft)] cursor-pointer truncate"
              >
                {n.title || 'Untitled note'}
              </button>
            ))}
            {serverMode && matches.isLoading && <p>Searching notes…</p>}
            {serverMode && matches.isError && <button onClick={() => void matches.refetch()}>Retry search</button>}
            {wikiQuery.trim() && (!serverMode || (matches.isSuccess && !matches.isFetching)) && (
              <button
                type="button"
                onClick={async () => {
                  const created = await onCreateLinkedNote(wikiQuery.trim());
                  insertWikiLink(created, true);
                }}
                className="block w-full rounded-[5px] border border-dashed border-[var(--accent-border)] px-2 py-1.5 text-left text-xs font-medium text-[var(--accent-primary)] hover:bg-[var(--accent-soft)] cursor-pointer"
              >
                + Create &amp; link &ldquo;{wikiQuery.trim()}&rdquo;
              </button>
            )}
          </div>
        </div>
      )}

      {/* Open Document Editor Canvas */}
      <div className="py-3 min-h-[380px]">
        <EditorContent editor={editor} />
      </div>

      {/* KaTeX Equation Modal */}
      <Dialog
        open={mathModalOpen}
        onOpenChange={setMathModalOpen}
        title="Insert Mathematical Equation (KaTeX)"
        maxWidth="sm"
      >
        <div className="space-y-3">
          <Input
            label="LaTeX Expression"
            mono
            value={mathLatex}
            onChange={(e) => setMathLatex(e.target.value)}
            placeholder="\\text{Attention}(Q,K,V)=\\operatorname{softmax}(\\frac{QK^T}{\\sqrt{d_k}})V"
          />
          <div className="flex items-center gap-3 text-xs">
            <label className="inline-flex items-center gap-1.5 cursor-pointer">
              <input
                type="radio"
                checked={mathBlockMode}
                onChange={() => setMathBlockMode(true)}
              />
              Display Block
            </label>
            <label className="inline-flex items-center gap-1.5 cursor-pointer">
              <input
                type="radio"
                checked={!mathBlockMode}
                onChange={() => setMathBlockMode(false)}
              />
              Inline Math
            </label>
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setMathModalOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              onClick={() => {
                if (mathBlockMode) {
                  editor.chain().focus().insertBlockMath({ latex: mathLatex }).run();
                } else {
                  editor.chain().focus().insertInlineMath({ latex: mathLatex }).run();
                }
                setMathModalOpen(false);
              }}
            >
              Insert Equation
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}

function ToolbarBtn({
  label,
  active,
  onClick,
  icon,
}: {
  label: string;
  active?: boolean;
  onClick: () => void;
  icon: React.ReactNode;
}) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      aria-pressed={active}
      onClick={onClick}
      className={`rounded-[var(--radius-xs)] p-1.5 cursor-pointer transition-colors ${
        active
          ? 'bg-[var(--accent-soft)] text-[var(--accent-starlight)]'
          : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
      }`}
    >
      {icon}
    </button>
  );
}
