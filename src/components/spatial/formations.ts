export type ParticleFormation =
  | 'celestial_core'
  | 'orbital_system'
  | 'knowledge_nebula'
  | 'data_wave'
  | 'focus_ring'
  | 'digital_matrix';

export const PARTICLE_FORMATIONS: readonly ParticleFormation[] = [
  'celestial_core',
  'orbital_system',
  'knowledge_nebula',
  'data_wave',
  'focus_ring',
  'digital_matrix',
] as const;

export interface FormationGeometryData {
  /** Interleaved xyz coordinates of length count * 3 in normalized bounds [-1, 1] */
  positions: Float32Array;
  /** Per-particle RGB color multipliers in [0, 1] */
  colors: Float32Array;
  /** Deterministic per-particle size & phase seed */
  seeds: Float32Array;
}

const PALETTE_LIGHT_ACCENT: ReadonlyArray<[number, number, number]> = [
  [0.39, 0.4, 0.95],  // Electric Indigo (#6366F1)
  [0.65, 0.71, 0.99], // Starlight (#A5B4FC)
  [0.65, 0.55, 0.98], // Nebula Violet (#A78BFA)
  [0.4, 0.91, 0.98],  // Cosmic Cyan (#67E8F9)
];

function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * Generates deterministic, smooth, identity-preserving 3D target coordinates
 * for each particle index i in [0, count), ensuring seamless morphing across formations.
 */
export function buildFormationData(
  formation: ParticleFormation,
  count: number,
  seedOffset = 104729,
): FormationGeometryData {
  const safeCount = Math.max(16, Math.floor(count));
  const positions = new Float32Array(safeCount * 3);
  const colors = new Float32Array(safeCount * 3);
  const seeds = new Float32Array(safeCount);

  const goldenAngle = Math.PI * (3 - Math.sqrt(5));
  const rand = mulberry32(seedOffset);

  for (let i = 0; i < safeCount; i++) {
    const t = i / safeCount;
    const u = (i + 0.5) / safeCount;
    const n1 = rand();
    const n2 = rand();
    const n3 = rand();

    let x = 0;
    let y = 0;
    let z = 0;

    switch (formation) {
      case 'celestial_core': {
        // Inner dense crystalline sphere + outer halo shell
        const isHalo = i % 4 === 0;
        const radius = isHalo ? 0.88 + n1 * 0.12 : 0.42 + n1 * 0.34;
        const ySphere = 1 - 2 * u;
        const rSlice = Math.sqrt(Math.max(0, 1 - ySphere * ySphere));
        const theta = goldenAngle * i;
        x = Math.cos(theta) * rSlice * radius;
        y = ySphere * radius;
        z = Math.sin(theta) * rSlice * radius;
        break;
      }

      case 'orbital_system': {
        // Multi-ring gyroscopic orbits with central nucleus
        if (i < safeCount * 0.16) {
          const r = 0.18 + n1 * 0.08;
          const ySphere = 1 - 2 * ((i + 0.5) / (safeCount * 0.16));
          const rSlice = Math.sqrt(Math.max(0, 1 - ySphere * ySphere));
          const theta = goldenAngle * i;
          x = Math.cos(theta) * rSlice * r;
          y = ySphere * r;
          z = Math.sin(theta) * rSlice * r;
        } else {
          const ringIdx = i % 3;
          const angle = t * Math.PI * 14 + n1 * 0.12;
          const ringR = ringIdx === 0 ? 0.52 : ringIdx === 1 ? 0.74 : 0.94;
          const rx = Math.cos(angle) * ringR;
          const rz = Math.sin(angle) * ringR;
          const tilt = ringIdx === 0 ? 0.42 : ringIdx === 1 ? -0.58 : 0.95;
          const cosT = Math.cos(tilt);
          const sinT = Math.sin(tilt);
          x = rx;
          y = rz * sinT + (n2 - 0.5) * 0.04;
          z = rz * cosT;
        }
        break;
      }

      case 'knowledge_nebula': {
        // Dual logarithmic constellation spiral arms with Z loft
        const arm = i % 2;
        const radius = Math.pow(u, 0.72) * 0.96;
        const spiralAngle = radius * 5.2 + arm * Math.PI + (n1 - 0.5) * 0.42;
        x = Math.cos(spiralAngle) * radius;
        z = Math.sin(spiralAngle) * radius;
        y = (n2 - 0.5) * (0.48 * (1 - radius * 0.55));
        break;
      }

      case 'data_wave': {
        // Flowing spatial harmonic lattice sheet
        const cols = Math.max(8, Math.round(Math.sqrt(safeCount)));
        const rows = Math.max(8, Math.ceil(safeCount / cols));
        const gx = ((i % cols) / Math.max(1, cols - 1)) * 2 - 1;
        const gz = (Math.floor(i / cols) / Math.max(1, rows - 1)) * 2 - 1;
        x = gx * 0.96;
        z = gz * 0.88;
        y =
          Math.sin(gx * 3.1 + gz * 2.1) * 0.24 +
          Math.cos(gx * 1.9 - gz * 2.8) * 0.16;
        break;
      }

      case 'focus_ring': {
        // Calm horizontal torus focus ring + polar anchor particles
        const majorR = 0.72;
        const minorR = 0.14 + (n1 - 0.5) * 0.05;
        const theta = t * Math.PI * 2 * 7;
        const phi = goldenAngle * i;
        const radial = majorR + minorR * Math.cos(phi);
        x = radial * Math.cos(theta);
        z = radial * Math.sin(theta);
        y = minorR * Math.sin(phi) + Math.sin(theta * 2) * 0.04;
        break;
      }

      case 'digital_matrix': {
        // Clean 3D spatial voxel grid lattice
        const side = Math.max(4, Math.ceil(Math.cbrt(safeCount)));
        const layerSize = side * side;
        const lx = i % side;
        const ly = Math.floor((i % layerSize) / side);
        const lz = Math.floor(i / layerSize);
        const norm = (val: number) => (side <= 1 ? 0 : (val / (side - 1)) * 1.64 - 0.82);
        x = norm(lx);
        y = norm(ly);
        z = norm(lz);
        break;
      }
    }

    positions[i * 3] = x;
    positions[i * 3 + 1] = y;
    positions[i * 3 + 2] = z;

    const cIdx = i % PALETTE_LIGHT_ACCENT.length;
    const nextIdx = (cIdx + 1) % PALETTE_LIGHT_ACCENT.length;
    const blend = n3;
    const cA = PALETTE_LIGHT_ACCENT[cIdx];
    const cB = PALETTE_LIGHT_ACCENT[nextIdx];
    colors[i * 3] = cA[0] * (1 - blend) + cB[0] * blend;
    colors[i * 3 + 1] = cA[1] * (1 - blend) + cB[1] * blend;
    colors[i * 3 + 2] = cA[2] * (1 - blend) + cB[2] * blend;

    seeds[i] = 0.4 + n2 * 0.85;
  }

  return { positions, colors, seeds };
}
