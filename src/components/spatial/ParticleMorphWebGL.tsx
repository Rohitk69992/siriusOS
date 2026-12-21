import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { buildFormationData, type ParticleFormation } from './formations';

export interface ParticleMorphWebGLProps {
  formation: ParticleFormation;
  particleCount: number;
  interactive: boolean;
  driftSpeed?: number;
  opacity?: number;
  pointSize?: number;
  radiusScale?: number;
  colorScheme?: 'dark' | 'light';
  pageVisible: boolean;
  onContextLost?: () => void;
  className?: string;
}

const VERTEX_SHADER = `
  attribute vec3 aTarget;
  attribute float aSeed;
  attribute vec3 aColor;

  uniform float uTime;
  uniform float uMorph;
  uniform float uPointScale;
  uniform float uDriftStrength;
  uniform vec2 uPointer;
  uniform float uPointerStrength;
  uniform float uScale;

  varying vec3 vColor;
  varying float vDepthAlpha;

  float easeCubicOut(float t) {
    float inv = 1.0 - t;
    return 1.0 - inv * inv * inv;
  }

  void main() {
    float tMorph = easeCubicOut(clamp(uMorph, 0.0, 1.0));
    vec3 basePos = mix(position, aTarget, tMorph) * uScale;

    // Gentle deterministic orbital breathing
    float phase = aSeed * 6.2831853 + uTime * 0.72;
    basePos.x += sin(phase + basePos.y * 1.4) * 0.022 * uDriftStrength;
    basePos.y += cos(phase * 0.85 + basePos.x * 1.2) * 0.022 * uDriftStrength;
    basePos.z += sin(phase * 0.65) * 0.018 * uDriftStrength;

    // Subtle pointer field repulsion without buffer reallocation
    if (uPointerStrength > 0.001) {
      vec2 delta = basePos.xy - uPointer;
      float dist = length(delta);
      float influence = smoothstep(0.68, 0.0, dist) * uPointerStrength;
      vec2 pushDir = dist > 0.0001 ? (delta / dist) : vec2(0.0, 1.0);
      basePos.xy += pushDir * influence * 0.19;
      basePos.z += influence * 0.14;
    }

    vec4 mvPosition = modelViewMatrix * vec4(basePos, 1.0);
    gl_Position = projectionMatrix * mvPosition;

    float depthFactor = clamp(2.8 / max(1.0, -mvPosition.z), 0.55, 1.85);
    gl_PointSize = clamp(uPointScale * aSeed * depthFactor, 1.5, 16.0);

    vColor = aColor;
    vDepthAlpha = clamp(depthFactor * 0.78, 0.35, 1.0);
  }
`;

const FRAGMENT_SHADER = `
  uniform float uOpacity;
  uniform float uThemePolarity;

  varying vec3 vColor;
  varying float vDepthAlpha;

  void main() {
    vec2 centered = gl_PointCoord - vec2(0.5);
    float distSq = dot(centered, centered);
    if (distSq > 0.25) discard;

    float core = exp(-distSq * 15.0);
    float halo = smoothstep(0.5, 0.06, sqrt(distSq)) * 0.42;
    float alpha = clamp((core + halo) * uOpacity * vDepthAlpha, 0.0, 1.0);

    vec3 tint = uThemePolarity < 0.5
      ? vColor * vec3(0.72, 0.7, 0.92)
      : mix(vColor, vec3(0.95, 0.97, 1.0), core * 0.35);

    gl_FragColor = vec4(tint, alpha);
  }
`;

export function ParticleMorphWebGL({
  formation,
  particleCount,
  interactive,
  driftSpeed = 1,
  opacity = 0.85,
  pointSize = 6.2,
  radiusScale = 1,
  colorScheme = 'dark',
  pageVisible,
  onContextLost,
  className = '',
}: ParticleMorphWebGLProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const onContextLostRef = useRef(onContextLost);
  onContextLostRef.current = onContextLost;

  const stateRef = useRef({
    morphProgress: 1,
    activeRotationY: 0,
    pointerTargetX: 0,
    pointerTargetY: 0,
    pointerCurrentX: 0,
    pointerCurrentY: 0,
    pointerStrengthTarget: 0,
    pointerStrengthCurrent: 0,
    currentCount: particleCount,
    isVisibleInViewport: true,
    pageVisible,
    interactive,
    driftSpeed,
    opacity,
    pointSize,
    radiusScale,
    colorScheme,
  });

  stateRef.current.pageVisible = pageVisible;
  stateRef.current.interactive = interactive;
  stateRef.current.driftSpeed = driftSpeed;
  stateRef.current.opacity = opacity;
  stateRef.current.pointSize = pointSize;
  stateRef.current.radiusScale = radiusScale;
  stateRef.current.colorScheme = colorScheme;

  const glObjectsRef = useRef<{
    geometry: THREE.BufferGeometry;
    material: THREE.ShaderMaterial;
    fromPositions: Float32Array;
    toPositions: Float32Array;
  } | null>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const canvas = document.createElement('canvas');
    canvas.style.width = '100%';
    canvas.style.height = '100%';
    canvas.style.display = 'block';
    container.appendChild(canvas);

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        canvas,
        alpha: true,
        antialias: false,
        powerPreference: 'high-performance',
      });
    } catch {
      container.removeChild(canvas);
      onContextLostRef.current?.();
      return;
    }

    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    renderer.setPixelRatio(dpr);
    renderer.setClearColor(0x000000, 0);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 20);
    camera.position.set(0, 0, 3.05);

    const initialData = buildFormationData(formation, particleCount);
    const fromPositions = new Float32Array(initialData.positions);
    const toPositions = new Float32Array(initialData.positions);

    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(fromPositions, 3));
    geometry.setAttribute('aTarget', new THREE.BufferAttribute(toPositions, 3));
    geometry.setAttribute('aColor', new THREE.BufferAttribute(initialData.colors, 3));
    geometry.setAttribute('aSeed', new THREE.BufferAttribute(initialData.seeds, 1));

    const material = new THREE.ShaderMaterial({
      vertexShader: VERTEX_SHADER,
      fragmentShader: FRAGMENT_SHADER,
      transparent: true,
      depthWrite: false,
      blending: colorScheme === 'light' ? THREE.NormalBlending : THREE.AdditiveBlending,
      uniforms: {
        uTime: { value: 0 },
        uMorph: { value: 1 },
        uPointScale: { value: pointSize * dpr },
        uDriftStrength: { value: 1 },
        uPointer: { value: new THREE.Vector2(0, 0) },
        uPointerStrength: { value: 0 },
        uScale: { value: radiusScale },
        uOpacity: { value: opacity },
        uThemePolarity: { value: colorScheme === 'light' ? 0 : 1 },
      },
    });

    const points = new THREE.Points(geometry, material);
    scene.add(points);
    glObjectsRef.current = { geometry, material, fromPositions, toPositions };

    const updateSize = () => {
      const width = Math.max(container.clientWidth, 1);
      const height = Math.max(container.clientHeight, 1);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      renderer.setSize(width, height, false);
    };
    updateSize();

    const resizeObserver = new ResizeObserver(updateSize);
    resizeObserver.observe(container);

    const intersectionObserver = new IntersectionObserver(
      (entries) => {
        stateRef.current.isVisibleInViewport = entries[0]?.isIntersecting ?? true;
      },
      { threshold: 0.01 },
    );
    intersectionObserver.observe(container);

    const onPointerMove = (e: PointerEvent) => {
      if (!stateRef.current.interactive) return;
      const rect = container.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;
      const nx = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      const ny = -(((e.clientY - rect.top) / rect.height) * 2 - 1);
      stateRef.current.pointerTargetX = nx * 1.15;
      stateRef.current.pointerTargetY = ny * 0.95;
      stateRef.current.pointerStrengthTarget = 1;
    };

    const onPointerLeave = () => {
      stateRef.current.pointerStrengthTarget = 0;
    };

    const handleContextLost = (e: Event) => {
      e.preventDefault();
      onContextLostRef.current?.();
    };

    window.addEventListener('pointermove', onPointerMove, { passive: true });
    container.addEventListener('pointerleave', onPointerLeave);
    canvas.addEventListener('webglcontextlost', handleContextLost);

    let rafId = 0;
    let lastTs = performance.now();
    let elapsed = 0;

    const animate = (now: number) => {
      rafId = requestAnimationFrame(animate);
      const st = stateRef.current;
      const dt = Math.min(0.05, Math.max(0.001, (now - lastTs) / 1000));
      lastTs = now;

      if (!st.pageVisible || !st.isVisibleInViewport) {
        return;
      }

      elapsed += dt * st.driftSpeed;

      if (st.morphProgress < 1) {
        st.morphProgress = Math.min(1, st.morphProgress + dt * 0.95);
      }

      // Smooth spring-like restoration for pointer field
      const pointerRate = Math.min(1, dt * 8.5);
      st.pointerCurrentX += (st.pointerTargetX - st.pointerCurrentX) * pointerRate;
      st.pointerCurrentY += (st.pointerTargetY - st.pointerCurrentY) * pointerRate;
      st.pointerStrengthCurrent +=
        (st.pointerStrengthTarget - st.pointerStrengthCurrent) * Math.min(1, dt * 5.2);

      st.activeRotationY += dt * 0.11 * st.driftSpeed;
      points.rotation.y = st.activeRotationY + (st.interactive ? st.pointerCurrentX * 0.14 : 0);
      points.rotation.x = st.interactive ? -st.pointerCurrentY * 0.1 : 0.08;

      material.blending = st.colorScheme === 'light' ? THREE.NormalBlending : THREE.AdditiveBlending;
      material.uniforms.uTime.value = elapsed;
      material.uniforms.uMorph.value = st.morphProgress;
      material.uniforms.uPointScale.value = st.pointSize * dpr;
      material.uniforms.uScale.value = st.radiusScale;
      material.uniforms.uOpacity.value = st.opacity;
      material.uniforms.uThemePolarity.value = st.colorScheme === 'light' ? 0 : 1;
      material.uniforms.uPointer.value.set(st.pointerCurrentX, st.pointerCurrentY);
      material.uniforms.uPointerStrength.value = st.interactive ? st.pointerStrengthCurrent : 0;

      renderer.render(scene, camera);
    };

    rafId = requestAnimationFrame(animate);

    return () => {
      cancelAnimationFrame(rafId);
      resizeObserver.disconnect();
      intersectionObserver.disconnect();
      window.removeEventListener('pointermove', onPointerMove);
      container.removeEventListener('pointerleave', onPointerLeave);
      canvas.removeEventListener('webglcontextlost', handleContextLost);
      geometry.dispose();
      material.dispose();
      renderer.dispose();
      if (canvas.parentNode === container) {
        container.removeChild(canvas);
      }
      glObjectsRef.current = null;
    };
  }, [particleCount]);

  // Trigger smooth formation transition without recreating buffers or WebGL context
  useEffect(() => {
    const gl = glObjectsRef.current;
    if (!gl) return;
    const st = stateRef.current;
    const m = st.morphProgress;
    const inv = 1 - m;
    const eased = 1 - inv * inv * inv;

    // Bake current interpolated position into fromPositions so morphing mid-flight stays seamless
    for (let i = 0; i < gl.fromPositions.length; i++) {
      gl.fromPositions[i] = gl.fromPositions[i] * (1 - eased) + gl.toPositions[i] * eased;
    }
    const nextData = buildFormationData(formation, st.currentCount);
    gl.toPositions.set(nextData.positions);

    const posAttr = gl.geometry.getAttribute('position') as THREE.BufferAttribute;
    const targetAttr = gl.geometry.getAttribute('aTarget') as THREE.BufferAttribute;
    posAttr.needsUpdate = true;
    targetAttr.needsUpdate = true;
    st.morphProgress = 0;
  }, [formation]);

  return (
    <div
      ref={containerRef}
      data-renderer="webgl"
      data-formation={formation}
      className={className}
      aria-hidden="true"
    />
  );
}
