import { useEffect, useRef } from 'react';
import { buildFormationData, type ParticleFormation } from './formations';

export interface ParticleMorph2DFallbackProps {
  formation: ParticleFormation;
  particleCount: number;
  animate: boolean;
  opacity?: number;
  radiusScale?: number;
  colorScheme?: 'dark' | 'light';
  className?: string;
}

/**
 * Lightweight Canvas 2D renderer used when WebGL is unavailable, context is lost,
 * or when rendering a calm single-frame static constellation in Focus / reduced-motion modes.
 */
export function ParticleMorph2DFallback({
  formation,
  particleCount,
  animate,
  opacity = 0.72,
  radiusScale = 1,
  colorScheme = 'dark',
  className = '',
}: ParticleMorph2DFallbackProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const morphRef = useRef<{
    from: Float32Array;
    to: Float32Array;
    colors: Float32Array;
    seeds: Float32Array;
    progress: number;
    angle: number;
  } | null>(null);

  useEffect(() => {
    const next = buildFormationData(formation, particleCount);
    if (!morphRef.current || morphRef.current.to.length !== next.positions.length) {
      morphRef.current = {
        from: new Float32Array(next.positions),
        to: new Float32Array(next.positions),
        colors: next.colors,
        seeds: next.seeds,
        progress: 1,
        angle: 0.35,
      };
    } else {
      const m = morphRef.current;
      const t = 1 - Math.pow(1 - m.progress, 3);
      for (let i = 0; i < m.from.length; i++) {
        m.from[i] = m.from[i] * (1 - t) + m.to[i] * t;
      }
      m.to.set(next.positions);
      m.progress = animate ? 0 : 1;
    }
  }, [formation, particleCount, animate]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    let rafId = 0;
    let lastTs = performance.now();

    const drawFrame = (dt: number) => {
      const rect = canvas.getBoundingClientRect();
      const width = Math.max(rect.width, 1);
      const height = Math.max(rect.height, 1);
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
      }

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);

      const m = morphRef.current;
      if (!m) return;

      if (animate) {
        if (m.progress < 1) {
          m.progress = Math.min(1, m.progress + dt * 0.9);
        }
        m.angle += dt * 0.14;
      }

      const t = 1 - Math.pow(1 - m.progress, 3);
      const cosA = Math.cos(m.angle);
      const sinA = Math.sin(m.angle);
      const scale = Math.min(width, height) * 0.36 * radiusScale;
      const cx = width * 0.5;
      const cy = height * 0.5;
      const count = m.seeds.length;

      for (let i = 0; i < count; i++) {
        const idx = i * 3;
        const x = m.from[idx] * (1 - t) + m.to[idx] * t;
        const y = m.from[idx + 1] * (1 - t) + m.to[idx + 1] * t;
        const z = m.from[idx + 2] * (1 - t) + m.to[idx + 2] * t;

        const rx = x * cosA - z * sinA;
        const rz = x * sinA + z * cosA;
        const depth = 2.6 / Math.max(1.1, 2.8 - rz);

        const sx = cx + rx * scale * depth;
        const sy = cy - y * scale * depth;
        const dotR = Math.max(0.8, 1.4 * m.seeds[i] * depth);

        const r = Math.round((colorScheme === 'light' ? 0.68 : 1) * m.colors[idx] * 255);
        const g = Math.round((colorScheme === 'light' ? 0.65 : 1) * m.colors[idx + 1] * 255);
        const b = Math.round((colorScheme === 'light' ? 0.92 : 1) * m.colors[idx + 2] * 255);
        const alpha = Math.min(1, Math.max(0.14, depth * 0.52 * opacity));

        ctx.fillStyle = `rgba(${r}, ${g}, ${b}, ${alpha.toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(sx, sy, dotR, 0, Math.PI * 2);
        ctx.fill();
      }
    };

    if (!animate) {
      drawFrame(0);
      return;
    }

    const loop = (now: number) => {
      const dt = Math.min(0.05, Math.max(0.001, (now - lastTs) / 1000));
      lastTs = now;
      drawFrame(dt);
      rafId = requestAnimationFrame(loop);
    };
    rafId = requestAnimationFrame(loop);

    return () => {
      cancelAnimationFrame(rafId);
    };
  }, [animate, formation, particleCount, opacity, radiusScale, colorScheme]);

  return (
    <canvas
      ref={canvasRef}
      data-renderer={animate ? 'fallback-2d' : 'static-2d'}
      data-formation={formation}
      className={`block w-full h-full ${className}`}
      aria-hidden="true"
    />
  );
}
