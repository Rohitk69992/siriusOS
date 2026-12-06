import { useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import type { MotionPreference } from '@/types/settings';
import type { GraphEdge, GraphNode } from '@/utils/graph';

// Entity hex colors matching Midnight / Light semantic tokens
const TYPE_HEX: Record<string, string> = {
  note: '#818CF8',
  resource: '#60A5FA',
  project: '#34D399',
  task: '#FBBF24',
  learning_topic: '#C084FC',
  goal: '#F472B6',
};

interface Vec3 {
  x: number;
  y: number;
  z: number;
}

/**
 * Deterministic 3D force-relaxed cluster layout so graph positions remain reproducible
 * across re-renders without per-frame continuous physics CPU cost.
 */
function compute3DPositions(nodes: GraphNode[], edges: GraphEdge[]): Map<string, Vec3> {
  const positions = new Map<string, Vec3>();
  const count = nodes.length;
  if (count === 0) return positions;

  const goldenAngle = Math.PI * (3 - Math.sqrt(5));
  nodes.forEach((n, idx) => {
    if (count === 1) {
      positions.set(n.key, { x: 0, y: 0, z: 0 });
      return;
    }
    const y = 1 - (idx / (count - 1)) * 2;
    const radiusAtY = Math.sqrt(Math.max(0, 1 - y * y));
    const theta = goldenAngle * idx;
    const shell = n.degree > 0 ? 7.5 : 10.5;
    positions.set(n.key, {
      x: Math.cos(theta) * radiusAtY * shell,
      y: y * shell,
      z: Math.sin(theta) * radiusAtY * shell,
    });
  });

  // 42 deterministic spring-repulsion relaxation steps
  for (let iter = 0; iter < 42; iter += 1) {
    const disp = new Map<string, Vec3>();
    for (const n of nodes) disp.set(n.key, { x: 0, y: 0, z: 0 });

    for (let i = 0; i < nodes.length; i += 1) {
      for (let j = i + 1; j < nodes.length; j += 1) {
        const a = nodes[i].key;
        const b = nodes[j].key;
        const pa = positions.get(a)!;
        const pb = positions.get(b)!;
        const dx = pa.x - pb.x;
        const dy = pa.y - pb.y;
        const dz = pa.z - pb.z;
        const dist = Math.hypot(dx, dy, dz) || 0.25;
        const force = 16 / (dist * dist);
        const fx = (dx / dist) * force;
        const fy = (dy / dist) * force;
        const fz = (dz / dist) * force;
        disp.get(a)!.x += fx;
        disp.get(a)!.y += fy;
        disp.get(a)!.z += fz;
        disp.get(b)!.x -= fx;
        disp.get(b)!.y -= fy;
        disp.get(b)!.z -= fz;
      }
    }

    for (const e of edges) {
      const pa = positions.get(e.source);
      const pb = positions.get(e.target);
      if (!pa || !pb) continue;
      const dx = pb.x - pa.x;
      const dy = pb.y - pa.y;
      const dz = pb.z - pa.z;
      const dist = Math.hypot(dx, dy, dz) || 0.25;
      const attract = (dist - 4.2) * 0.085;
      const fx = (dx / dist) * attract;
      const fy = (dy / dist) * attract;
      const fz = (dz / dist) * attract;
      disp.get(e.source)!.x += fx;
      disp.get(e.source)!.y += fy;
      disp.get(e.source)!.z += fz;
      disp.get(e.target)!.x -= fx;
      disp.get(e.target)!.y -= fy;
      disp.get(e.target)!.z -= fz;
    }

    for (const n of nodes) {
      const p = positions.get(n.key)!;
      const d = disp.get(n.key)!;
      d.x -= p.x * 0.025;
      d.y -= p.y * 0.025;
      d.z -= p.z * 0.025;
      p.x = Math.max(-18, Math.min(18, p.x + Math.max(-1.2, Math.min(1.2, d.x))));
      p.y = Math.max(-15, Math.min(15, p.y + Math.max(-1.2, Math.min(1.2, d.y))));
      p.z = Math.max(-18, Math.min(18, p.z + Math.max(-1.2, Math.min(1.2, d.z))));
    }
  }

  return positions;
}

export function KnowledgeGraph3DCanvas({
  nodes,
  edges,
  selectedKey,
  selectedNeighborKeys,
  resolvedTheme,
  motionMode,
  pageVisible,
  performanceMode,
  zoomCommand,
  resetCommand,
  focusCommand,
  onSelectNode,
  onOpenNode,
  onWebGLFailure,
}: {
  nodes: GraphNode[];
  edges: GraphEdge[];
  selectedKey: string | null;
  selectedNeighborKeys: Set<string>;
  resolvedTheme: 'dark' | 'light';
  motionMode: MotionPreference;
  pageVisible: boolean;
  performanceMode: boolean;
  zoomCommand: { seq: number; delta: number };
  resetCommand: number;
  focusCommand: number;
  onSelectNode: (key: string) => void;
  onOpenNode: (route: string) => void;
  onWebGLFailure: () => void;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const labelRefs = useRef<Map<string, HTMLDivElement>>(new Map());
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const targetLookRef = useRef<THREE.Vector3>(new THREE.Vector3(0, 0, 0));
  const targetCamPosRef = useRef<THREE.Vector3 | null>(null);
  const needsRenderRef = useRef<boolean>(true);
  const hoveredKeyRef = useRef<string | null>(null);

  const [hoveredInfo, setHoveredInfo] = useState<{
    key: string;
    label: string;
    degree: number;
    entityType: string;
    x: number;
    y: number;
  } | null>(null);

  const layoutPositions = useMemo(() => compute3DPositions(nodes, edges), [nodes, edges]);

  // Select which labels stay visible cleanly (selected + neighbors + top hubs, max 24)
  const labelNodes = useMemo(() => {
    const picked: GraphNode[] = [];
    const seen = new Set<string>();
    const add = (n: GraphNode) => {
      if (!seen.has(n.key)) {
        seen.add(n.key);
        picked.push(n);
      }
    };
    if (selectedKey) {
      for (const n of nodes) {
        if (selectedNeighborKeys.has(n.key)) add(n);
      }
    }
    const sorted = [...nodes].sort((a, b) => b.degree - a.degree);
    for (const n of sorted) {
      if (picked.length >= 22) break;
      add(n);
    }
    return picked;
  }, [nodes, selectedKey, selectedNeighborKeys]);

  // External Zoom command
  useEffect(() => {
    if (zoomCommand.seq === 0 || !cameraRef.current || !controlsRef.current) return;
    const cam = cameraRef.current;
    const ctrl = controlsRef.current;
    const offset = cam.position.clone().sub(ctrl.target);
    const nextDist = Math.max(6, Math.min(55, offset.length() * (zoomCommand.delta > 0 ? 0.82 : 1.22)));
    offset.setLength(nextDist);
    cam.position.copy(ctrl.target).add(offset);
    ctrl.update();
    needsRenderRef.current = true;
  }, [zoomCommand]);

  // External Reset View command
  useEffect(() => {
    if (resetCommand === 0 || !cameraRef.current || !controlsRef.current) return;
    targetLookRef.current.set(0, 0, 0);
    targetCamPosRef.current = new THREE.Vector3(0, 3.5, 22);
    needsRenderRef.current = true;
  }, [resetCommand]);

  // External Focus on Selected Node command (triggered cleanly by button or selection)
  useEffect(() => {
    if (focusCommand === 0 || !selectedKey || !cameraRef.current) return;
    const p = layoutPositions.get(selectedKey);
    if (!p) return;
    const target = new THREE.Vector3(p.x, p.y, p.z);
    targetLookRef.current.copy(target);
    const dir = cameraRef.current.position.clone().sub(controlsRef.current?.target ?? target);
    if (dir.lengthSq() < 0.01) dir.set(0, 1, 1);
    dir.normalize().multiplyScalar(11.5);
    targetCamPosRef.current = target.clone().add(dir);
    needsRenderRef.current = true;
  }, [focusCommand, selectedKey, layoutPositions]);

  const activeStateRef = useRef({
    motionMode,
    pageVisible,
    selectedKey,
    onSelectNode,
    onOpenNode,
  });
  activeStateRef.current = { motionMode, pageVisible, selectedKey, onSelectNode, onOpenNode };

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    let renderer: THREE.WebGLRenderer | null = null;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: !performanceMode,
        alpha: true,
        powerPreference: 'default',
      });
    } catch {
      onWebGLFailure();
      return;
    }

    const dpr = performanceMode ? 1 : Math.min(window.devicePixelRatio || 1, 1.5);
    renderer.setPixelRatio(dpr);
    const width = Math.max(320, container.clientWidth || 720);
    const height = Math.max(320, container.clientHeight || 520);
    renderer.setSize(width, height);
    renderer.setClearColor(0x000000, 0);

    const domEl = renderer.domElement;
    domEl.style.width = '100%';
    domEl.style.height = '100%';
    domEl.style.display = 'block';
    container.prepend(domEl);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(46, width / height, 0.1, 180);
    camera.position.set(0, 3.5, 22);
    cameraRef.current = camera;

    const controls = new OrbitControls(camera, domEl);
    controls.enableDamping = motionMode !== 'off';
    controls.dampingFactor = 0.08;
    controls.enablePan = true;
    controls.minDistance = 5.5;
    controls.maxDistance = 56;
    controls.rotateSpeed = 0.72;
    controls.zoomSpeed = 0.85;
    controlsRef.current = controls;

    // Subtle ambient reference grid ring in center plane
    const accentHex = resolvedTheme === 'dark' ? '#818CF8' : '#4F46E5';
    const mutedEdgeHex = resolvedTheme === 'dark' ? '#3F434D' : '#CBD5E1';

    // Build node meshes
    const sphereGeo = new THREE.SphereGeometry(1, 20, 16);
    const haloGeo = new THREE.SphereGeometry(1.45, 20, 16);
    const meshByKey = new Map<string, THREE.Mesh>();
    const haloByKey = new Map<string, THREE.Mesh>();
    const nodeMetaByMesh = new Map<THREE.Object3D, GraphNode>();
    const disposables: Array<{ dispose: () => void }> = [sphereGeo, haloGeo];

    for (const node of nodes) {
      const pos = layoutPositions.get(node.key) ?? { x: 0, y: 0, z: 0 };
      const radius = Math.min(0.75, 0.34 + node.degree * 0.065);
      const isSelected = node.key === selectedKey;
      const isNeighbor = !selectedKey || selectedNeighborKeys.has(node.key);
      const baseColor = new THREE.Color(TYPE_HEX[node.entityType] ?? '#A1A1AA');

      const mat = new THREE.MeshBasicMaterial({
        color: baseColor,
        transparent: true,
        opacity: isNeighbor ? 0.96 : 0.2,
      });
      disposables.push(mat);

      const mesh = new THREE.Mesh(sphereGeo, mat);
      mesh.position.set(pos.x, pos.y, pos.z);
      mesh.scale.setScalar(radius);
      scene.add(mesh);
      meshByKey.set(node.key, mesh);
      nodeMetaByMesh.set(mesh, node);

      if (isSelected || isNeighbor) {
        const haloMat = new THREE.MeshBasicMaterial({
          color: baseColor,
          transparent: true,
          opacity: isSelected ? 0.28 : 0.07,
          depthWrite: false,
        });
        disposables.push(haloMat);
        const halo = new THREE.Mesh(haloGeo, haloMat);
        halo.position.copy(mesh.position);
        halo.scale.setScalar(radius);
        scene.add(halo);
        haloByKey.set(node.key, halo);
      }
    }

    // Build edge line segments batched cleanly (highlighted vs muted)
    const hiPts: number[] = [];
    const dimPts: number[] = [];
    for (const edge of edges) {
      const s = layoutPositions.get(edge.source);
      const t = layoutPositions.get(edge.target);
      if (!s || !t) continue;
      const highlighted =
        !selectedKey || edge.source === selectedKey || edge.target === selectedKey;
      const bucket = highlighted ? hiPts : dimPts;
      bucket.push(s.x, s.y, s.z, t.x, t.y, t.z);
    }

    if (hiPts.length > 0) {
      const hiGeo = new THREE.BufferGeometry();
      hiGeo.setAttribute('position', new THREE.Float32BufferAttribute(hiPts, 3));
      const hiMat = new THREE.LineBasicMaterial({
        color: accentHex,
        transparent: true,
        opacity: selectedKey ? 0.78 : 0.48,
      });
      scene.add(new THREE.LineSegments(hiGeo, hiMat));
      disposables.push(hiGeo, hiMat);
    }

    if (dimPts.length > 0) {
      const dimGeo = new THREE.BufferGeometry();
      dimGeo.setAttribute('position', new THREE.Float32BufferAttribute(dimPts, 3));
      const dimMat = new THREE.LineBasicMaterial({
        color: mutedEdgeHex,
        transparent: true,
        opacity: 0.16,
      });
      scene.add(new THREE.LineSegments(dimGeo, dimMat));
      disposables.push(dimGeo, dimMat);
    }

    // Pointer interaction (raycast selection, hover, drag threshold guard)
    const raycaster = new THREE.Raycaster();
    const pointerNdc = new THREE.Vector2();
    const downPos = { x: 0, y: 0 };
    const clickableMeshes = Array.from(meshByKey.values());

    const pickNode = (clientX: number, clientY: number): { node: GraphNode; sx: number; sy: number } | null => {
      const rect = domEl.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return null;
      pointerNdc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
      pointerNdc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointerNdc, camera);
      const hits = raycaster.intersectObjects(clickableMeshes, false);
      const first = hits[0];
      if (!first) return null;
      const meta = nodeMetaByMesh.get(first.object);
      if (!meta) return null;
      return { node: meta, sx: clientX - rect.left, sy: clientY - rect.top };
    };

    const onPointerDown = (e: PointerEvent) => {
      downPos.x = e.clientX;
      downPos.y = e.clientY;
    };

    const onPointerMove = (e: PointerEvent) => {
      const picked = pickNode(e.clientX, e.clientY);
      if (picked) {
        domEl.style.cursor = 'pointer';
        if (hoveredKeyRef.current !== picked.node.key) {
          hoveredKeyRef.current = picked.node.key;
        }
        setHoveredInfo({
          key: picked.node.key,
          label: picked.node.label,
          degree: picked.node.degree,
          entityType: picked.node.entityType.replace('_', ' '),
          x: picked.sx,
          y: picked.sy,
        });
      } else {
        domEl.style.cursor = 'grab';
        if (hoveredKeyRef.current !== null) {
          hoveredKeyRef.current = null;
          setHoveredInfo(null);
        }
      }
    };

    const onClick = (e: MouseEvent) => {
      const moved = Math.hypot(e.clientX - downPos.x, e.clientY - downPos.y);
      if (moved > 5) return;
      const picked = pickNode(e.clientX, e.clientY);
      if (picked) {
        activeStateRef.current.onSelectNode(picked.node.key);
        needsRenderRef.current = true;
      }
    };

    const onDblClick = (e: MouseEvent) => {
      const picked = pickNode(e.clientX, e.clientY);
      if (picked) {
        activeStateRef.current.onOpenNode(picked.node.route);
      }
    };

    const onControlsChange = () => {
      needsRenderRef.current = true;
    };

    domEl.addEventListener('pointerdown', onPointerDown);
    domEl.addEventListener('pointermove', onPointerMove);
    domEl.addEventListener('click', onClick);
    domEl.addEventListener('dblclick', onDblClick);
    controls.addEventListener('change', onControlsChange);

    const onContextLost = (ev: Event) => {
      ev.preventDefault();
      onWebGLFailure();
    };
    domEl.addEventListener('webglcontextlost', onContextLost);

    let inView = true;
    const io =
      typeof IntersectionObserver !== 'undefined'
        ? new IntersectionObserver(
            (entries) => {
              inView = entries[0]?.isIntersecting ?? true;
              if (inView) needsRenderRef.current = true;
            },
            { threshold: 0.05 },
          )
        : null;
    io?.observe(container);

    const ro =
      typeof ResizeObserver !== 'undefined'
        ? new ResizeObserver(() => {
            if (!renderer || !container) return;
            const w = Math.max(240, container.clientWidth);
            const h = Math.max(240, container.clientHeight);
            camera.aspect = w / h;
            camera.updateProjectionMatrix();
            renderer.setSize(w, h);
            needsRenderRef.current = true;
          })
        : null;
    ro?.observe(container);

    const projectLabels = () => {
      const w = container.clientWidth || 720;
      const h = container.clientHeight || 520;
      const proj = new THREE.Vector3();
      labelRefs.current.forEach((el, key) => {
        const pos = layoutPositions.get(key);
        if (!pos) return;
        proj.set(pos.x, pos.y + 0.65, pos.z).project(camera);
        if (proj.z > 1 || proj.z < -1) {
          el.style.opacity = '0';
          return;
        }
        const sx = (proj.x * 0.5 + 0.5) * w;
        const sy = (-proj.y * 0.5 + 0.5) * h;
        el.style.opacity = '1';
        el.style.transform = `translate3d(${Math.round(sx)}px, ${Math.round(sy)}px, 0) translate(-50%, -100%)`;
      });
    };

    let rafId = 0;
    const tick = () => {
      rafId = requestAnimationFrame(tick);
      if (!renderer || !inView || !activeStateRef.current.pageVisible) return;

      let cameraMoved = false;
      if (targetCamPosRef.current) {
        if (camera.position.distanceTo(targetCamPosRef.current) > 0.04) {
          camera.position.lerp(targetCamPosRef.current, activeStateRef.current.motionMode === 'off' ? 1 : 0.1);
          cameraMoved = true;
        } else {
          camera.position.copy(targetCamPosRef.current);
          targetCamPosRef.current = null;
        }
      }

      if (controls.target.distanceTo(targetLookRef.current) > 0.03) {
        controls.target.lerp(targetLookRef.current, activeStateRef.current.motionMode === 'off' ? 1 : 0.12);
        cameraMoved = true;
      }

      const controlsChanged = controls.update();
      if (needsRenderRef.current || cameraMoved || controlsChanged) {
        renderer.render(scene, camera);
        projectLabels();
        needsRenderRef.current = false;
      }
    };

    renderer.render(scene, camera);
    projectLabels();
    rafId = requestAnimationFrame(tick);

    return () => {
      cancelAnimationFrame(rafId);
      io?.disconnect();
      ro?.disconnect();
      controls.removeEventListener('change', onControlsChange);
      controls.dispose();
      domEl.removeEventListener('pointerdown', onPointerDown);
      domEl.removeEventListener('pointermove', onPointerMove);
      domEl.removeEventListener('click', onClick);
      domEl.removeEventListener('dblclick', onDblClick);
      domEl.removeEventListener('webglcontextlost', onContextLost);
      for (const item of disposables) {
        item.dispose();
      }
      renderer?.dispose();
      cameraRef.current = null;
      controlsRef.current = null;
      if (domEl.parentNode === container) {
        container.removeChild(domEl);
      }
    };
  }, [nodes, edges, layoutPositions, selectedKey, selectedNeighborKeys, resolvedTheme, performanceMode, motionMode, onWebGLFailure]);

  return (
    <div
      ref={containerRef}
      role="region"
      aria-label="Interactive 3D SiriusOS Knowledge Graph"
      className="relative w-full h-[460px] sm:h-[540px] overflow-hidden select-none"
    >
      {/* Crisp HTML projected node labels */}
      <div className="pointer-events-none absolute inset-0 overflow-hidden">
        {labelNodes.map((n) => {
          const isSelected = n.key === selectedKey;
          return (
            <div
              key={n.key}
              ref={(el) => {
                if (el) labelRefs.current.set(n.key, el);
                else labelRefs.current.delete(n.key);
              }}
              style={{ left: 0, top: 0 }}
              className={`absolute whitespace-nowrap rounded-[4px] px-1.5 py-0.5 text-[10.5px] transition-opacity duration-150 ${
                isSelected
                  ? 'bg-[var(--bg-elevated)]/95 text-[var(--text-primary)] font-medium border border-[var(--accent-border)]'
                  : 'text-[var(--text-secondary)] bg-[var(--bg-app)]/70'
              }`}
            >
              {n.label.length > 26 ? `${n.label.slice(0, 24)}…` : n.label}
            </div>
          );
        })}
      </div>

      {/* Hover Tooltip */}
      {hoveredInfo && (
        <div
          style={{
            left: Math.min(hoveredInfo.x + 12, (containerRef.current?.clientWidth ?? 600) - 180),
            top: Math.max(8, hoveredInfo.y - 36),
          }}
          className="pointer-events-none absolute z-20 rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-elevated)] px-2.5 py-1.5 text-xs shadow-[var(--shadow-sm)]"
        >
          <div className="font-medium text-[var(--text-primary)]">{hoveredInfo.label}</div>
          <div className="text-[10.5px] text-[var(--text-muted)] capitalize">
            {hoveredInfo.entityType} · {hoveredInfo.degree} link(s)
          </div>
        </div>
      )}

      {/* Subtle Bottom Controls Hint */}
      <div className="pointer-events-none absolute bottom-2.5 left-3 text-[11px] font-mono text-[var(--text-muted)] bg-[var(--bg-app)]/75 px-2 py-0.5 rounded">
        Drag to rotate · Right-drag/Shift to pan · Scroll to zoom · Double-click node to open
      </div>
    </div>
  );
}
