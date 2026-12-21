import { lazy, Suspense, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { serverMode } from '@/services/workspace';
import { request } from '@/services/workspaceApi';
import { useNavigate } from 'react-router-dom';
import {
  ArrowUpRight,
  Box,
  Crosshair,
  Maximize2,
  Network,
  RotateCcw,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { ParticleMorphCanvas } from '@/components/spatial/ParticleMorphCanvas';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Skeleton } from '@/components/ui/Feedback';
import { Input } from '@/components/ui/Input';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import { MinimalEmptyState, PageHeader } from '@/components/ui/WorkspacePrimitives';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { resolveTheme } from '@/hooks/useThemeEffect';
import { useWorkspacePreferences, useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import type { EntityType } from '@/types/domain';
import { buildKnowledgeGraph, type GraphNode } from '@/utils/graph';

const LazyKnowledgeGraph3D = lazy(() =>
  import('./KnowledgeGraph3DCanvas').then((m) => ({ default: m.KnowledgeGraph3DCanvas })),
);

const TYPE_COLORS: Record<string, string> = {
  note: 'var(--cat-note)',
  resource: 'var(--cat-resource)',
  project: 'var(--cat-project)',
  task: 'var(--cat-task)',
  learning_topic: 'var(--cat-topic)',
  goal: 'var(--cat-goal)',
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
  const { data: prefs } = useWorkspacePreferences();
  const { mode, pageVisible, isMobile, performanceMode, interactive3d, webglSupported } =
    useEffectiveMotion();

  const [graphView, setGraphView] = useState<'2d' | '3d'>('2d');
  const [webglFailed, setWebglFailed] = useState(false);
  const [zoom3dCmd, setZoom3dCmd] = useState({ seq: 0, delta: 1 });
  const [reset3dCmd, setReset3dCmd] = useState(0);
  const [focus3dCmd, setFocus3dCmd] = useState(0);

  const [enabledTypes, setEnabledTypes] = useState<Set<EntityType>>(
    () => new Set(['note', 'resource', 'project', 'task', 'learning_topic', 'goal']),
  );
  const [search, setSearch] = useState('');
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [localNeighborhoodOnly, setLocalNeighborhoodOnly] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [dragStart, setDragStart] = useState<{ x: number; y: number } | null>(null);

  const resolvedTheme = resolveTheme(prefs?.theme ?? 'dark');
  const canRender3d = interactive3d && !performanceMode && webglSupported && !webglFailed;

  const params = new URLSearchParams({ limit: '250' });
  for (const type of enabledTypes) params.append('entityTypes', type);
  if (search.trim()) params.set('search', search.trim());
  if (localNeighborhoodOnly && selectedKey) {
    const [type, id] = selectedKey.split(':');
    params.set('focusEntityType', type);
    params.set('focusEntityId', id);
  }
  const serverGraph = useQuery({
    queryKey: ['server', 'graph', params.toString()], enabled: serverMode && enabledTypes.size > 0,
    queryFn: ({signal}) => request<{
      nodes: Array<{key:string; id:string; entityType:EntityType; title:string; degree:number}>;
      edges: Array<{id:string|null; sourceKey:string; targetKey:string; label:string}>;
      truncated:boolean; totalNodes:number;
    }>('graph?' + params, {signal}),
  });
  const rawGraph = useMemo(() => {
    if (!serverMode) return snapshot ? buildKnowledgeGraph(snapshot) : { nodes: [], edges: [] };
    const graph = serverGraph.data;
    const routes: Record<string, string> = {
      note: '/knowledge/notes/', resource: '/knowledge/vault/', project: '/execution/projects/',
      task: '/execution/tasks?task=', goal: '/learning/goals?goal=', learning_topic: '/learning?topic=',
    };
    return {
      nodes: (graph?.nodes ?? []).map(n => ({...n, label: n.title, route: routes[n.entityType] + n.id})),
      edges: (graph?.edges ?? []).map(e => ({id: e.id ?? [e.sourceKey,e.targetKey,e.label].join('/'),
        source: e.sourceKey, target: e.targetKey, relationLabel:e.label})),
    };
  }, [snapshot, serverGraph.data]);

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

    if (q && !serverMode) {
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

  if (!snapshot) return null;

  const selectedNode: GraphNode | undefined = rawGraph.nodes.find((n) => n.key === selectedKey);

  const toggleType = (type: EntityType) => {
    setEnabledTypes((prev) => {
      const next = new Set(prev);
      if (next.has(type)) next.delete(type);
      else next.add(type);
      return next;
    });
  };

  const focusSelectedNode = (targetKey = selectedKey) => {
    if (!targetKey) return;
    if (graphView === '3d' && canRender3d) {
      setFocus3dCmd((n) => n + 1);
      return;
    }
    const pos = visibleGraph.positions.get(targetKey);
    if (!pos) return;
    const nextZoom = Math.max(zoom, 1.2);
    setZoom(nextZoom);
    setPan({
      x: 450 - pos.x * nextZoom,
      y: 280 - pos.y * nextZoom,
    });
  };

  return (
    <div className="space-y-6">
      {serverGraph.data?.truncated && <p role="status">Showing {serverGraph.data.nodes.length} of {serverGraph.data.totalNodes} nodes. Refine the search to see more.</p>}
      {serverGraph.isError && <button onClick={() => void serverGraph.refetch()}>Graph unavailable. Retry</button>}
      <PageHeader
        eyebrow="Knowledge Universe"
        title="Knowledge Graph"
        subtitle="Explore structural links across Notes, Vault resources, Projects, Tasks, and Learning topics."
        actions={
          <div className="flex flex-wrap items-center gap-1.5">
            {/* 2D / 3D Switcher */}
            <div className="flex items-center rounded-[6px] border border-[var(--border-subtle)] p-0.5 mr-1">
              <button
                type="button"
                onClick={() => setGraphView('2d')}
                className={`inline-flex items-center gap-1 rounded-[5px] px-2 py-1 text-xs cursor-pointer transition-colors ${
                  graphView === '2d'
                    ? 'bg-[var(--bg-active)] text-[var(--text-primary)] font-medium'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                <Network className="w-3.5 h-3.5" /> 2D
              </button>
              <button
                type="button"
                onClick={() => setGraphView('3d')}
                className={`inline-flex items-center gap-1 rounded-[5px] px-2 py-1 text-xs cursor-pointer transition-colors ${
                  graphView === '3d'
                    ? 'bg-[var(--bg-active)] text-[var(--text-primary)] font-medium'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                <Box className="w-3.5 h-3.5" /> 3D
              </button>
            </div>

            <Button
              size="xs"
              variant="ghost"
              icon={<ZoomOut className="w-3.5 h-3.5" />}
              onClick={() => {
                if (graphView === '3d' && canRender3d) {
                  setZoom3dCmd((prev) => ({ seq: prev.seq + 1, delta: -1 }));
                } else {
                  setZoom((z) => Math.max(0.5, Number((z - 0.15).toFixed(2))));
                }
              }}
              aria-label="Zoom out graph"
            />
            {graphView === '2d' && (
              <span className="font-mono text-xs px-1 text-[var(--text-secondary)]">
                {Math.round(zoom * 100)}%
              </span>
            )}
            <Button
              size="xs"
              variant="ghost"
              icon={<ZoomIn className="w-3.5 h-3.5" />}
              onClick={() => {
                if (graphView === '3d' && canRender3d) {
                  setZoom3dCmd((prev) => ({ seq: prev.seq + 1, delta: 1 }));
                } else {
                  setZoom((z) => Math.min(2.2, Number((z + 0.15).toFixed(2))));
                }
              }}
              aria-label="Zoom in graph"
            />
            <Button
              size="xs"
              variant="ghost"
              disabled={!selectedKey}
              icon={<Crosshair className="w-3.5 h-3.5" />}
              onClick={() => focusSelectedNode(selectedKey)}
            >
              Focus Selected
            </Button>
            <Button
              size="xs"
              variant="ghost"
              icon={<RotateCcw className="w-3.5 h-3.5" />}
              onClick={() => {
                setZoom(1);
                setPan({ x: 0, y: 0 });
                setLocalNeighborhoodOnly(false);
                if (graphView === '3d' && canRender3d) {
                  setReset3dCmd((n) => n + 1);
                }
              }}
            >
              Reset View
            </Button>
          </div>
        }
      />

      {/* Flat Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {FILTERABLE_TYPES.map((item) => {
            const active = enabledTypes.has(item.type);
            return (
              <button
                key={item.type}
                type="button"
                onClick={() => toggleType(item.type)}
                className={`inline-flex items-center gap-1.5 rounded-[6px] px-2 py-1 text-xs cursor-pointer transition-colors ${
                  active
                    ? 'bg-[var(--bg-active)] text-[var(--text-primary)] font-medium'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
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
            variant={localNeighborhoodOnly ? 'primary' : 'ghost'}
            disabled={!selectedKey}
            icon={<Maximize2 className="w-3.5 h-3.5" />}
            onClick={() => setLocalNeighborhoodOnly((v) => !v)}
          >
            Local Neighborhood
          </Button>
        </div>
      </div>

      {rawGraph.edges.length === 0 ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
          <div className="lg:col-span-7">
            <MinimalEmptyState
              title="Create and connect your notes to begin building your knowledge graph."
              description="Use [[wiki-links]] inside Notes or associate resources, projects, and tasks to visualize your connected knowledge."
              action={
                <Button size="sm" variant="primary" onClick={() => navigate('/knowledge/notes')}>
                  Open Notes
                </Button>
              }
            />
          </div>
          <SpatialSurface level="panel" className="lg:col-span-5 h-[240px] relative overflow-hidden">
            <ParticleMorphCanvas
              formation="knowledge_nebula"
              particleCount={220}
              interactive
              opacity={0.78}
              className="w-full h-full"
            />
          </SpatialSurface>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_300px] gap-6 items-start">
          <div className="rounded-[var(--radius-lg)] border border-[var(--border-primary)] overflow-hidden relative bg-[var(--bg-app)] shadow-[var(--shadow-md)]">
            {graphView === '3d' && !canRender3d && (
              <div className="flex items-center justify-between gap-2 border-b border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 py-1.5 text-xs text-[var(--text-secondary)]">
                <span>
                  {!webglSupported || webglFailed
                    ? 'WebGL is unavailable on this browser context — showing interactive 2D graph fallback.'
                    : performanceMode
                      ? 'Performance Mode disables 3D scenes — showing 2D graph.'
                      : 'Interactive 3D is turned off in Settings — showing 2D graph.'}
                </span>
                <button
                  type="button"
                  onClick={() => setGraphView('2d')}
                  className="text-[var(--accent-primary)] hover:underline shrink-0 cursor-pointer"
                >
                  Use 2D
                </button>
              </div>
            )}

            {graphView === '3d' && canRender3d ? (
              <>
                {isMobile && (
                  <div className="border-b border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 py-1.5 text-[11px] text-[var(--text-muted)]">
                    Tip: 2D view offers faster touch responsiveness on small mobile screens.
                  </div>
                )}
                <Suspense fallback={<Skeleton className="h-[460px] sm:h-[540px] w-full" />}>
                  <LazyKnowledgeGraph3D
                    nodes={visibleGraph.nodes}
                    edges={visibleGraph.edges}
                    selectedKey={selectedKey}
                    selectedNeighborKeys={selectedNeighborKeys}
                    resolvedTheme={resolvedTheme}
                    motionMode={mode}
                    pageVisible={pageVisible}
                    performanceMode={performanceMode}
                    zoomCommand={zoom3dCmd}
                    resetCommand={reset3dCmd}
                    focusCommand={focus3dCmd}
                    onSelectNode={(key) => setSelectedKey(key)}
                    onOpenNode={(route) => navigate(route)}
                    onWebGLFailure={() => setWebglFailed(true)}
                  />
                </Suspense>
              </>
            ) : (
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
            )}
          </div>

          <SpatialSurface level="panel" className="p-4 lg:sticky lg:top-4">
            <aside className="space-y-4">
              <div className="text-[10.5px] font-semibold uppercase tracking-[0.08em] text-[var(--text-muted)]">
                Selected Node
              </div>
              {!selectedNode ? (
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                  Click any node in the graph to inspect its connections or open the underlying record.
                </p>
              ) : (
                <div className="space-y-4">
                  <div>
                    <Badge variant="accent">{selectedNode.entityType.replace('_', ' ')}</Badge>
                    <h2 className="text-sm font-semibold text-[var(--text-primary)] mt-1.5">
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

                  <div className="border-t border-[var(--border-subtle)] pt-3 space-y-1.5">
                    <div className="text-[10.5px] font-semibold uppercase tracking-[0.08em] text-[var(--text-muted)]">
                      Connected Items
                    </div>
                    <ul className="divide-y divide-[var(--border-subtle)] max-h-64 overflow-y-auto text-xs">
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
                                className="w-full text-left px-1.5 py-2 rounded-[var(--radius-xs)] hover:bg-[var(--bg-hover)] cursor-pointer transition-colors"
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
            </aside>
          </SpatialSurface>
        </div>
      )}
    </div>
  );
}
