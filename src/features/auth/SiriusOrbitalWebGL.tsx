import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import type { MotionPreference } from '@/types/settings';

/**
 * Lazy-loaded Three.js 3D Sirius celestial orbital sphere.
 * Features a geodesic wireframe lattice, dual inclined orbital rings,
 * restrained indigo/violet particle field, cursor-responsive tilt,
 * automatic offscreen/hidden pausing, and full GPU disposal on unmount.
 */
export function SiriusOrbitalWebGL({
  mode,
  pageVisible,
  resolvedTheme,
  performanceMode,
  onWebGLFailure,
}: {
  mode: MotionPreference;
  pageVisible: boolean;
  resolvedTheme: 'dark' | 'light';
  performanceMode: boolean;
  onWebGLFailure: () => void;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const pointerRef = useRef({ x: 0, y: 0, targetX: 0, targetY: 0 });
  const inViewRef = useRef(true);
  const activeMotionRef = useRef({ mode, pageVisible });
  activeMotionRef.current = { mode, pageVisible };

  useEffect(() => {
    if (mode !== 'full') return;
    const onPointerMove = (e: PointerEvent) => {
      const nx = (e.clientX / Math.max(1, window.innerWidth) - 0.5) * 2;
      const ny = (e.clientY / Math.max(1, window.innerHeight) - 0.5) * 2;
      pointerRef.current.targetX = nx;
      pointerRef.current.targetY = ny;
    };
    window.addEventListener('pointermove', onPointerMove, { passive: true });
    return () => window.removeEventListener('pointermove', onPointerMove);
  }, [mode]);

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
    const width = Math.max(320, container.clientWidth || 540);
    const height = Math.max(320, container.clientHeight || 540);
    renderer.setSize(width, height);
    renderer.setClearColor(0x000000, 0);

    const domEl = renderer.domElement;
    domEl.style.width = '100%';
    domEl.style.height = '100%';
    domEl.style.display = 'block';
    container.appendChild(domEl);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(40, width / height, 0.1, 100);
    camera.position.set(0, 0.35, 7.6);

    const rootGroup = new THREE.Group();
    scene.add(rootGroup);

    const indigoColor = new THREE.Color(resolvedTheme === 'dark' ? '#818CF8' : '#4F46E5');
    const violetColor = new THREE.Color(resolvedTheme === 'dark' ? '#A78BFA' : '#7C3AED');
    const neutralColor = new THREE.Color(resolvedTheme === 'dark' ? '#EDEEF0' : '#475569');

    // Outer geodesic orbital sphere
    const outerIco = new THREE.IcosahedronGeometry(1.55, 1);
    const wireGeo = new THREE.WireframeGeometry(outerIco);
    const wireMat = new THREE.LineBasicMaterial({
      color: indigoColor,
      transparent: true,
      opacity: resolvedTheme === 'dark' ? 0.24 : 0.22,
    });
    const sphereWire = new THREE.LineSegments(wireGeo, wireMat);
    rootGroup.add(sphereWire);

    // Subtle vertex stars on outer icosahedron vertices
    const nodeDotMat = new THREE.PointsMaterial({
      color: violetColor,
      size: 0.06,
      transparent: true,
      opacity: 0.72,
    });
    const sphereNodes = new THREE.Points(outerIco, nodeDotMat);
    rootGroup.add(sphereNodes);

    // Inner bright Sirius star octahedron core
    const coreGeo = new THREE.OctahedronGeometry(0.42, 0);
    const coreMat = new THREE.MeshBasicMaterial({
      color: indigoColor,
      wireframe: true,
      transparent: true,
      opacity: 0.55,
    });
    const coreMesh = new THREE.Mesh(coreGeo, coreMat);
    rootGroup.add(coreMesh);

    const innerSparkGeo = new THREE.SphereGeometry(0.11, 12, 12);
    const innerSparkMat = new THREE.MeshBasicMaterial({
      color: neutralColor,
    });
    const innerSpark = new THREE.Mesh(innerSparkGeo, innerSparkMat);
    rootGroup.add(innerSpark);

    // Dual inclined orbital rings
    const ringGeo1 = new THREE.TorusGeometry(2.35, 0.008, 8, 96);
    const ringMat1 = new THREE.LineBasicMaterial({
      color: indigoColor,
      transparent: true,
      opacity: resolvedTheme === 'dark' ? 0.34 : 0.28,
    });
    const ring1 = new THREE.Mesh(ringGeo1, ringMat1);
    ring1.rotation.set(Math.PI * 0.37, Math.PI * 0.14, 0);
    rootGroup.add(ring1);

    const ringGeo2 = new THREE.TorusGeometry(2.85, 0.006, 8, 108);
    const ringMat2 = new THREE.LineBasicMaterial({
      color: violetColor,
      transparent: true,
      opacity: resolvedTheme === 'dark' ? 0.22 : 0.2,
    });
    const ring2 = new THREE.Mesh(ringGeo2, ringMat2);
    ring2.rotation.set(-Math.PI * 0.32, Math.PI * 0.28, Math.PI * 0.12);
    rootGroup.add(ring2);

    // Sparse orbital celestial particle halo
    const particleCount = performanceMode ? 64 : 150;
    const positions = new Float32Array(particleCount * 3);
    const colors = new Float32Array(particleCount * 3);
    for (let i = 0; i < particleCount; i += 1) {
      const theta = (i / particleCount) * Math.PI * 2 * 3.17;
      const phi = Math.acos(1 - 2 * ((i + 0.5) / particleCount));
      const r = 2.0 + (i % 7) * 0.22;
      positions[i * 3] = r * Math.sin(phi) * Math.cos(theta);
      positions[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta) * 0.65;
      positions[i * 3 + 2] = r * Math.cos(phi);

      const c = i % 3 === 0 ? indigoColor : i % 3 === 1 ? violetColor : neutralColor;
      colors[i * 3] = c.r;
      colors[i * 3 + 1] = c.g;
      colors[i * 3 + 2] = c.b;
    }
    const particleGeo = new THREE.BufferGeometry();
    particleGeo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    particleGeo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    const particleMat = new THREE.PointsMaterial({
      size: 0.045,
      vertexColors: true,
      transparent: true,
      opacity: resolvedTheme === 'dark' ? 0.72 : 0.58,
    });
    const particles = new THREE.Points(particleGeo, particleMat);
    rootGroup.add(particles);

    const onContextLost = (ev: Event) => {
      ev.preventDefault();
      onWebGLFailure();
    };
    domEl.addEventListener('webglcontextlost', onContextLost);

    const observer =
      typeof IntersectionObserver !== 'undefined'
        ? new IntersectionObserver(
            (entries) => {
              inViewRef.current = entries[0]?.isIntersecting ?? true;
            },
            { threshold: 0.05 },
          )
        : null;
    observer?.observe(container);

    const resizeObserver =
      typeof ResizeObserver !== 'undefined'
        ? new ResizeObserver(() => {
            if (!renderer || !container) return;
            const w = Math.max(240, container.clientWidth);
            const h = Math.max(240, container.clientHeight);
            camera.aspect = w / h;
            camera.updateProjectionMatrix();
            renderer.setSize(w, h);
          })
        : null;
    resizeObserver?.observe(container);

    let rafId = 0;
    let lastTime = performance.now();

    // Render initial static frame cleanly even in reduced mode
    renderer.render(scene, camera);

    const renderLoop = (now: number) => {
      rafId = requestAnimationFrame(renderLoop);
      const { mode: curMode, pageVisible: curVisible } = activeMotionRef.current;
      if (!curVisible || !inViewRef.current || curMode !== 'full' || !renderer) {
        lastTime = now;
        return;
      }

      const dt = Math.min(0.05, Math.max(0, (now - lastTime) / 1000));
      lastTime = now;

      pointerRef.current.x += (pointerRef.current.targetX - pointerRef.current.x) * 0.05;
      pointerRef.current.y += (pointerRef.current.targetY - pointerRef.current.y) * 0.05;

      sphereWire.rotation.y += dt * 0.14;
      sphereWire.rotation.x += dt * 0.06;
      sphereNodes.rotation.copy(sphereWire.rotation);
      coreMesh.rotation.y -= dt * 0.22;
      coreMesh.rotation.z += dt * 0.1;

      ring1.rotation.z += dt * 0.09;
      ring2.rotation.z -= dt * 0.07;
      particles.rotation.y += dt * 0.05;

      rootGroup.rotation.y = pointerRef.current.x * 0.22;
      rootGroup.rotation.x = pointerRef.current.y * 0.14;

      renderer.render(scene, camera);
    };

    if (mode === 'full') {
      rafId = requestAnimationFrame(renderLoop);
    }

    return () => {
      if (rafId) cancelAnimationFrame(rafId);
      observer?.disconnect();
      resizeObserver?.disconnect();
      domEl.removeEventListener('webglcontextlost', onContextLost);
      outerIco.dispose();
      wireGeo.dispose();
      wireMat.dispose();
      nodeDotMat.dispose();
      coreGeo.dispose();
      coreMat.dispose();
      innerSparkGeo.dispose();
      innerSparkMat.dispose();
      ringGeo1.dispose();
      ringMat1.dispose();
      ringGeo2.dispose();
      ringMat2.dispose();
      particleGeo.dispose();
      particleMat.dispose();
      renderer?.dispose();
      if (domEl.parentNode === container) {
        container.removeChild(domEl);
      }
    };
  }, [mode, performanceMode, resolvedTheme, onWebGLFailure]);

  return (
    <div
      ref={containerRef}
      aria-hidden="true"
      className="h-full w-full pointer-events-none select-none"
    />
  );
}
