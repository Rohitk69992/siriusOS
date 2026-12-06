import { useEffect, useRef } from 'react';
import type { MotionPreference } from '@/types/settings';

interface Particle {
  angle: number;
  radius: number;
  speed: number;
  tilt: number;
  size: number;
  color: string;
}

/**
 * Lightweight 2D Canvas orbital celestial visualization.
 * Used as the mobile alternative, performance-mode visual, or non-WebGL fallback.
 */
export function SiriusOrbitalCanvasFallback({
  mode,
  pageVisible,
  resolvedTheme,
  interactive = true,
}: {
  mode: MotionPreference;
  pageVisible: boolean;
  resolvedTheme: 'dark' | 'light';
  interactive?: boolean;
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const pointerRef = useRef({ x: 0, y: 0, targetX: 0, targetY: 0 });

  useEffect(() => {
    if (!interactive || mode !== 'full') return;
    const onMove = (e: PointerEvent) => {
      const nx = (e.clientX / Math.max(1, window.innerWidth) - 0.5) * 2;
      const ny = (e.clientY / Math.max(1, window.innerHeight) - 0.5) * 2;
      pointerRef.current.targetX = nx;
      pointerRef.current.targetY = ny;
    };
    window.addEventListener('pointermove', onMove, { passive: true });
    return () => window.removeEventListener('pointermove', onMove);
  }, [interactive, mode]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const indigo = resolvedTheme === 'dark' ? '#818CF8' : '#4F46E5';
    const violet = resolvedTheme === 'dark' ? '#A78BFA' : '#7C3AED';
    const muted = resolvedTheme === 'dark' ? 'rgba(237, 238, 240, 0.48)' : 'rgba(17, 19, 24, 0.35)';

    const particles: Particle[] = Array.from({ length: 48 }, (_, i) => ({
      angle: (i / 48) * Math.PI * 2,
      radius: 86 + (i % 7) * 14,
      speed: 0.08 + (i % 5) * 0.03,
      tilt: ((i % 4) - 1.5) * 0.32,
      size: i % 6 === 0 ? 1.8 : 1.15,
      color: i % 3 === 0 ? indigo : i % 3 === 1 ? violet : muted,
    }));

    let animId = 0;
    let lastTime = performance.now();
    let baseRot = 0;

    const drawFrame = (elapsedDelta: number) => {
      const rect = canvas.getBoundingClientRect();
      const width = Math.max(300, rect.width || 420);
      const height = Math.max(300, rect.height || 420);
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
      }

      ctx.save();
      ctx.scale(dpr, dpr);
      ctx.clearRect(0, 0, width, height);

      pointerRef.current.x += (pointerRef.current.targetX - pointerRef.current.x) * 0.06;
      pointerRef.current.y += (pointerRef.current.targetY - pointerRef.current.y) * 0.06;

      const cx = width / 2 + pointerRef.current.x * 12;
      const cy = height / 2 + pointerRef.current.y * 10;

      // Ambient subtle indigo aura
      const grad = ctx.createRadialGradient(cx, cy, 8, cx, cy, 175);
      grad.addColorStop(
        0,
        resolvedTheme === 'dark' ? 'rgba(129, 140, 248, 0.14)' : 'rgba(79, 70, 229, 0.10)',
      );
      grad.addColorStop(1, 'transparent');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(cx, cy, 175, 0, Math.PI * 2);
      ctx.fill();

      // Concentric orbital rings
      const drawOrbit = (rx: number, ry: number, rot: number, color: string, alpha: number) => {
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(rot);
        ctx.strokeStyle = color;
        ctx.globalAlpha = alpha;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();
      };

      drawOrbit(124, 46, -0.45 + baseRot * 0.35 + pointerRef.current.x * 0.08, indigo, 0.38);
      drawOrbit(148, 56, 0.55 - baseRot * 0.25 + pointerRef.current.y * 0.08, violet, 0.28);
      drawOrbit(92, 92, baseRot * 0.15, muted, 0.22);

      // Orbiting celestial particles
      for (const p of particles) {
        const theta = p.angle + baseRot * p.speed * 4;
        const x0 = Math.cos(theta) * p.radius;
        const y0 = Math.sin(theta) * (p.radius * 0.42);
        const cosT = Math.cos(p.tilt);
        const sinT = Math.sin(p.tilt);
        const px = cx + (x0 * cosT - y0 * sinT);
        const py = cy + (x0 * sinT + y0 * cosT);
        ctx.fillStyle = p.color;
        ctx.beginPath();
        ctx.arc(px, py, p.size, 0, Math.PI * 2);
        ctx.fill();
      }

      // Sirius binary core spark
      ctx.fillStyle = resolvedTheme === 'dark' ? '#EDEEF0' : '#4F46E5';
      ctx.beginPath();
      ctx.arc(cx, cy, 3.2, 0, Math.PI * 2);
      ctx.fill();

      ctx.restore();
      baseRot += elapsedDelta;
    };

    drawFrame(0);

    if (mode !== 'full' || !pageVisible) {
      return;
    }

    const tick = (now: number) => {
      const dt = Math.min(0.05, Math.max(0, (now - lastTime) / 1000));
      lastTime = now;
      drawFrame(dt * 0.35);
      animId = requestAnimationFrame(tick);
    };
    animId = requestAnimationFrame(tick);

    return () => {
      if (animId) cancelAnimationFrame(animId);
    };
  }, [mode, pageVisible, resolvedTheme]);

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      className="h-full w-full pointer-events-none select-none"
    />
  );
}
