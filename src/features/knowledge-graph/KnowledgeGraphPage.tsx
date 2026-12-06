import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowUpRight, Maximize2, Network, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { EmptyState } from '@/components/ui/Feedback';
import { Input } from '@/components/ui/Input';
import { useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import type { EntityType } from '@/types/domain';
import { buildKnowledgeGraph, type GraphNode } from '@/utils/graph';

const TYPE_COLORS: Record<string, string> = {
  note: 'var(--accent-primary)',
  resource: 'var(--status-info)',
  project: 'var(--status-success)',
  task: 'var(--status-warning)',
  learning_topic: '#C084FC',
  goal: '#F472B6',
};

const FILTERABLE_TYPES: Array<{ type: EntityType; label: string }> = [
  { type: 'note', label: 'Notes' },
  { type: 'resource', label: 'Resources' },
  { type: 'project', label: 'Projects' },
  { type: 'task', label: 'Tasks' },
  { type: 'learning_topic', label: 'Topics' },
  { type: 'goal', label: 'Goals' },
];

export function KnowledgeGraphPage() {
  const navigate = useNavigate();
  const { data: snapshot } = useWorkspaceSnapshot();

  const [enabledTypes, setEnabledTypes] = useState<Set<EntityType>>(
    () => new Set(['note', 'resource', 'project', 'task', 'learning_topic', 'goal']),
  );
  const [search, setSearch] = useState('');
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [localNeighborhoodOnly, setLocalNeighborhoodOnly] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [dragStart, setDragStart] = useState<{ x: number; y: number } | null>(null);

  const rawGraph = useMemo(
    () => (snapshot ? buildKnowledgeGraph(snapshot) : { nodes: [], edges: [] }),
    [snapshot],
  );

  const visibleGraph = useMemo(() => {
    const q = search.trim().toLowerCase();
    const typeFilteredNodes = rawGraph.nodes.filter((n) => enabledTypes.has(n.entityType));
    const allowedSet = new Set(typeFilteredNodes.map((n) => n.key));

    let activeEdges = rawGraph.edges.filter(
      (e) => allowedSet.has(e.source) && allowedSet.has(e.target),
    );
    let activeNodes = typeFilteredNodes;

    if (localNeighborhoodOnly && selectedKey && allowedSet.has(selectedKey)) {
      const neighborKeys = new Set<string>([selectedKey]);
      for (const e of activeEdges) {
        if (e.source === selectedKey) neighborKeys.add(e.target);
        if (e.target === selectedKey) neighborKeys.add(e.source);
      }
      activeNodes = activeNodes.filter((n) => neighborKeys.has(n.key));
      activeEdges = activeEdges.filter(
        (e) => neighborKeys.has(e.source) && neighborKeys.has(e.target),
      );
    }

    if (q) {
      const matched = new Set(
        activeNodes.filter((n) => n.label.toLowerCase().includes(q)).map((n) => n.key),
      );
      for (const e of activeEdges) {
        if (matched.has(e.source)) matched.add(e.target);
        if (matched.has(e.target)) matched.add(e.source);
      }
      activeNodes = activeNodes.filter((n) => matched.has(n.key));
      activeEdges = activeEdges.filter((e) => matched.has(e.source) && matched.has(e.target));
    }

    // Deterministic force-relaxed layout on a 900x560 canvas
    const width = 900;
    const height = 560;
    const cx = width / 2;
    const cy = height / 2;

    const positions = new Map<string, { x: number; y: number }>();
    const count = activeNodes.length;
    activeNodes.forEach((n, idx) => {
      const angle = (2 * Math.PI * idx) / Math.max(1, count);
      const radius = count <= 1 ? 0 : Math.min(width, height) * (n.degree > 0 ? 0.3 : 0.42);
      positions.set(n.key, {
        x: cx + Math.cos(angle) * radius,
        y: cy + Math.sin(angle) * radius,
      });
    });

    // Run 35 light deterministic spring/repulsion iterations so connected nodes cluster cleanly
    for (let iter = 0; iter < 35; iter += 1) {
      const disp = new Map<string, { dx: number; dy: number }>();
      for (const n of activeNodes) disp.set(n.key, { dx: 0, dy: 0 });

      for (let i = 0; i < activeNodes.length; i += 1) {
        for (let j = i + 1; j < activeNodes.length; j += 1) {
          const a = activeNodes[i].key;
          const b = activeNodes[j].key;
          const pa = positions.get(a)!;
          const pb = positions.get(b)!;
          let dx = pa.x - pb.x;
          let dy = pa.y - pb.y;
          const dist = Math.hypot(dx, dy) || 1;
          const repulse = 3800 / (dist * dist);
          dx = (dx / dist) * repulse;
          dy = (dy / dist) * repulse;
          disp.get(a)!.dx += dx;
          disp.get(a)!.dy += dy;
          disp.get(b)!.dx -= dx;
          disp.get(b)!.dy -= dy;
        }
      }

      for (const e of activeEdges) {
        const pa = positions.get(e.source);
        const pb = positions.get(e.target);
        if (!pa || !pb) continue;
        const dx = pb.x - pa.x;
        const dy = pb.y - pa.y;
        const dist = Math.hypot(dx, dy) || 1;
        const attract = (dist - 125) * 0.08;
        const fx = (dx / dist) * attract;
        const fy = (dy / dist) * attract;
        disp.get(e.source)!.dx += fx;
        disp.get(e.source)!.dy += fy;
        disp.get(e.target)!.dx -= fx;
        disp.get(e.target)!.dy -= fy;
      }

      for (const n of activeNodes) {
        const p = positions.get(n.key)!;
        const d = disp.get(n.key)!;
        // Soft center gravity
        d.dx += (cx - p.x) * 0.025;
        d.dy += (cy - p.y) * 0.025;
        p.x = Math.max(48, Math.min(width - 48, p.x + Math.max(-18, Math.min(18, d.dx))));
        p.y = Math.max(40, Math.min(height - 40, p.y + Math.max(-18, Math.min(18, d.dy))));
      }
    }

    return { nodes: activeNodes, edges: activeEdges, positions };
  }, [rawGraph, enabledTypes, localNeighborhoodOnly, selectedKey, search]);

  if (!snapshot) return null;

  const selectedNode: GraphNode | undefined = rawGraph.nodes.find((n) => n.key === selectedKey);
  const selectedNeighborKeys = useMemo(() => {
    const set = new Set<string>();
    if (!selectedKey) return set;
    set.add(selectedKey);
    for (const e of visibleGraph.edges) {
      if (e.source === selectedKey) set.add(e.target);
      if (e.target === selectedKey) set.add(e.source);
    }
    return set;
  }, [selectedKey, visibleGraph.edges]);

  const toggleType = (type: EntityType) => {
    setEnabledTypes((prev) => {
      const next = new Set(prev);
      if (next.has(type)) next.delete(type);
      else next.add(type);
      return next;
    });
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
            <Network className="w-5 h-5 text-[var(--accent-primary)]" />
            Knowledge Graph
          </h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Live visualization of stored links across notes, resources, projects, tasks, and learning topics.
          </p>
        </div>

        <div className="flex items-center gap-1.5">
          <Button
            size="xs"
            variant="secondary"
            icon={<ZoomOut className="w-3.5 h-3.5" />}
            onClick={() => setZoom((z) => Math.max(0.5, Number((z - 0.15).toFixed(2))))}
            aria-label="Zoom out graph"
          />
          <span className="font-mono text-xs px-1.5 text-[var(--text-secondary)]">
            {Math.round(zoom * 100)}%
          </span>
          <Button
            size="xs"
            variant="secondary"
            icon={<ZoomIn className="w-3.5 h-3.5" />}
            onClick={() => setZoom((z) => Math.min(2.2, Number((z + 0.15).toFixed(2))))}
            aria-label="Zoom in graph"
          />
          <Button
            size="xs"
            variant="ghost"
            icon={<RotateCcw className="w-3.5 h-3.5" />}
            onClick={() => {
              setZoom(1);
              setPan({ x: 0, y: 0 });
              setLocalNeighborhoodOnly(false);
            }}
          >
            Reset View
          </Button>
        </div>
      </div>

      {/* Controls */}
      <Card padding="sm" className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {FILTERABLE_TYPES.map((item) => {
            const active = enabledTypes.has(item.type);
            return (
              <button
                key={item.type}
                type="button"
                onClick={() => toggleType(item.type)}
                className={`inline-flex items-center gap-1.5 rounded-[6px] border px-2 py-1 text-xs cursor-pointer ${
                  active
                    ? 'border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--text-primary)]'
                    : 'border-[var(--border-primary)] bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                }`}
              >
                <span
                  className="h-2 w-2 rounded-full"
                  style={{ backgroundColor: TYPE_COLORS[item.type] ?? 'var(--text-muted)' }}
                />
                {item.label}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2">
          <div className="w-48">
            <Input
              placeholder="Find node…"
              aria-label="Search knowledge graph nodes"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <Button
            size="xs"
            variant={localNeighborhoodOnly ? 'primary' : 'secondary'}
            disabled={!selectedKey}
            icon={<Maximize2 className="w-3.5 h-3.5" />}
            onClick={() => setLocalNeighborhoodOnly((v) => !v)}
          >
            Local Neighborhood
          </Button>
        </div>
      </Card>

      {rawGraph.edges.length === 0 ? (
        <EmptyState
          icon={<Network className="w-5 h-5" />}
          title="Create and connect your notes to begin building your knowledge graph."
          description="Use [[wiki-links]] inside Notes or associate resources, projects, and tasks to visualize your connected knowledge."
          action={
            <Button size="sm" variant="primary" onClick={() => navigate('/knowledge/notes')}>
              Open Notes
            </Button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-[1fr_280px] gap-4 items-start">
          <Card padding="none" className="overflow-hidden relative bg-[var(--bg-app)]">
            <svg
              role="img"
              aria-label="Interactive SiriusOS Knowledge Graph"
              viewBox="0 0 900 560"
              className="w-full h-[460px] sm:h-[540px] cursor-grab active:cursor-grabbing select-none"
              onMouseDown={(e) => setDragStart({ x: e.clientX - pan.x, y: e.clientY - pan.y })}
              onMouseMove={(e) => {
                if (dragStart) {
                  setPan({ x: e.clientX - dragStart.x, y: e.clientY - dragStart.y });
                }
              }}
              onMouseUp={() => setDragStart(null)}
              onMouseLeave={() => setDragStart(null)}
            >
              <g transform={`translate(${pan.x}, ${pan.y}) scale(${zoom})`}>
                {visibleGraph.edges.map((edge) => {
                  const s = visibleGraph.positions.get(edge.source);
                  const t = visibleGraph.positions.get(edge.target);
                  if (!s || !t) return null;
                  const highlighted =
                    !selectedKey ||
                    edge.source === selectedKey ||
                    edge.target === selectedKey;
                  return (
                    <line
                      key={edge.id}
                      x1={s.x}
                      y1={s.y}
                      x2={t.x}
                      y2={t.y}
                      stroke={highlighted ? 'var(--accent-primary)' : 'var(--border-primary)'}
                      strokeOpacity={highlighted ? 0.65 : 0.25}
                      strokeWidth={highlighted && selectedKey ? 1.8 : 1}
                    />
                  );
                })}

                {visibleGraph.nodes.map((node) => {
                  const pos = visibleGraph.positions.get(node.key);
                  if (!pos) return null;
                  const isSelected = node.key === selectedKey;
                  const isNeighbor = !selectedKey || selectedNeighborKeys.has(node.key);
                  const radius = Math.min(13, 6 + node.degree * 1.2);
                  const fill = TYPE_COLORS[node.entityType] ?? 'var(--text-secondary)';
                  return (
                    <g
                      key={node.key}
                      transform={`translate(${pos.x}, ${pos.y})`}
                      onClick={(e) => {
                        e.stopPropagation();
                        setSelectedKey(node.key);
                      }}
                      className="cursor-pointer"
                      opacity={isNeighbor ? 1 : 0.28}
                    >
                      <circle
                        r={radius}
                        fill={fill}
                        stroke={isSelected ? 'var(--text-primary)' : 'var(--bg-app)'}
                        strokeWidth={isSelected ? 2.5 : 1.5}
                      />
                      <text
                        y={radius + 13}
                        textAnchor="middle"
                        fontSize="10.5"
                        fill="var(--text-primary)"
                        fontWeight={isSelected ? '600' : '400'}
                      >
                        {node.label.length > 24 ? `${node.label.slice(0, 22)}…` : node.label}
                      </text>
                    </g>
                  );
                })}
              </g>
            </svg>
          </Card>

          <Card className="space-y-3">
            <div className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
              Selected Node
            </div>
            {!selectedNode ? (
              <p className="text-xs text-[var(--text-secondary)]">
                Click any node in the graph to inspect its connections or open the underlying record.
              </p>
            ) : (
              <div className="space-y-3">
                <div>
                  <Badge variant="accent">{selectedNode.entityType.replace('_', ' ')}</Badge>
                  <h2 className="text-sm font-semibold text-[var(--text-primary)] mt-1">
                    {selectedNode.label}
                  </h2>
                  <p className="text-xs font-mono text-[var(--text-muted)] mt-0.5">
                    {selectedNode.degree} direct connection(s)
                  </p>
                </div>

                <Button
                  size="sm"
                  variant="primary"
                  className="w-full"
                  icon={<ArrowUpRight className="w-3.5 h-3.5" />}
                  onClick={() => navigate(selectedNode.route)}
                >
                  Open Record
                </Button>

                <div className="border-t border-[var(--border-subtle)] pt-2 space-y-1">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                    Connected Items
                  </div>
                  <ul className="space-y-1 max-h-64 overflow-y-auto text-xs">
                    {visibleGraph.edges
                      .filter(
                        (e) => e.source === selectedNode.key || e.target === selectedNode.key,
                      )
                      .map((e) => {
                        const otherKey = e.source === selectedNode.key ? e.target : e.source;
                        const other = rawGraph.nodes.find((n) => n.key === otherKey);
                        if (!other) return null;
                        return (
                          <li key={e.id}>
                            <button
                              type="button"
                              onClick={() => setSelectedKey(other.key)}
                              className="w-full text-left rounded px-2 py-1 hover:bg-[var(--bg-hover)] cursor-pointer"
                            >
                              <div className="font-medium text-[var(--text-primary)] truncate">
                                {other.label}
                              </div>
                              <div className="text-[10.5px] text-[var(--text-muted)]">
                                {e.relationLabel} · {other.entityType.replace('_', ' ')}
                              </div>
                            </button>
                          </li>
                        );
                      })}
                  </ul>
                </div>
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
