/**
 * The landing page's timeline: everything is a pure function of scroll progress `p` (0 to 1).
 * No Three.js here, so it is unit-tested and shared by the scene and the page.
 *
 * It opens on the city from the air, with the site at its centre and the story's first words
 * over it, comes down to the working construction site, takes a close look at the tower,
 * follows its controlled collapse into a mountain of mixed debris, a scan of that debris, and
 * the separation of what it is made of.
 */

export interface Chapter {
  id:
    | "arrival"
    | "site"
    | "building"
    | "demolition"
    | "debris"
    | "scanning"
    | "identification"
    | "recovery"
    | "workspace";
  index: string;
  title: string;
  /** Progress range the chapter owns. */
  start: number;
  end: number;
  /** The frame shown when reduced motion replaces the scrubbed timeline. */
  still: number;
}

export const CHAPTERS: readonly Chapter[] = [
  { id: "arrival", index: "01", title: "Arrival", start: 0, end: 0.1, still: 0.03 },
  { id: "site", index: "02", title: "The site", start: 0.1, end: 0.18, still: 0.15 },
  { id: "building", index: "03", title: "The building", start: 0.18, end: 0.27, still: 0.235 },
  { id: "demolition", index: "04", title: "Demolition", start: 0.27, end: 0.42, still: 0.36 },
  { id: "debris", index: "05", title: "Debris", start: 0.42, end: 0.52, still: 0.49 },
  { id: "scanning", index: "06", title: "Scanning", start: 0.52, end: 0.63, still: 0.6 },
  {
    id: "identification",
    index: "07",
    title: "Identification",
    start: 0.63,
    end: 0.72,
    still: 0.69,
  },
  { id: "recovery", index: "08", title: "Recovery", start: 0.72, end: 0.87, still: 0.86 },
  { id: "workspace", index: "09", title: "CORE", start: 0.87, end: 1, still: 1 },
];

export const PHASE = {
  /** facade panels, scaffolding and formwork come away first */
  facade: [0.275, 0.345],
  /** the whole structure sinks, leans and folds into its footprint */
  collapse: [0.31, 0.445],
  /** dust rises with the collapse and drifts away while the pile settles */
  dust: [0.315, 0.52],
  scan: [0.545, 0.66],
  sort: [0.735, 0.865],
} as const;

export interface Category {
  id: "concrete" | "steel" | "timber" | "other";
  label: string;
  /** What the recovered stream becomes; plain description, no figures. */
  stream: string;
  colour: string;
}

export const CATEGORIES: readonly Category[] = [
  {
    id: "concrete",
    label: "Concrete",
    stream: "Crushed for recycled aggregate",
    colour: "#8fb6c8",
  },
  { id: "steel", label: "Steel", stream: "Sections and bar recovered", colour: "#e0a456" },
  { id: "timber", label: "Timber", stream: "Formwork and boards, stacked", colour: "#9cc07f" },
  {
    id: "other",
    label: "Glass & other",
    stream: "Glazing and fixings, separated",
    colour: "#c4a5d8",
  },
];

export const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
export const smoothstep = (a: number, b: number, x: number) => {
  const t = clamp01((x - a) / (b - a));
  return t * t * (3 - 2 * t);
};
export const easeInOutCubic = (t: number) =>
  t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
export const easeOutCubic = (t: number) => 1 - Math.pow(1 - t, 3);
export const easeInQuad = (t: number) => t * t;

export function chapterIndexAt(p: number): number {
  for (let i = CHAPTERS.length - 1; i >= 0; i--) {
    if (p >= (CHAPTERS[i]?.start ?? 0)) return i;
  }
  return 0;
}

/** 0 → 1 inside a chapter. */
export function chapterLocal(p: number, index: number): number {
  const c = CHAPTERS[index];
  return c ? clamp01((p - c.start) / (c.end - c.start)) : 0;
}

/** 0 → 1 inside a phase. */
export const phaseT = (p: number, phase: readonly [number, number]) =>
  clamp01((p - phase[0]) / (phase[1] - phase[0]));

type V3 = readonly [number, number, number];
interface Key {
  p: number;
  pos: V3;
  target: V3;
}

/**
 * Camera keyframes in metres. The tower (21 × 15 m, about 55 m tall) stands at the origin
 * in a site roughly 160 × 150 m; the recovery yard lies east of it (x ≈ 40–70).
 */
const KEYS: readonly Key[] = [
  { p: 0.0, pos: [-300, 330, 470], target: [0, 0, 0] },
  { p: 0.05, pos: [-225, 215, 350], target: [0, 6, 0] },
  { p: 0.1, pos: [-150, 118, 238], target: [0, 14, 0] },
  { p: 0.15, pos: [-105, 62, 158], target: [0, 20, 4] },
  { p: 0.2, pos: [-70, 30, 112], target: [2, 26, 0] },
  { p: 0.25, pos: [-50, 12, 86], target: [3, 28, 0] },
  { p: 0.29, pos: [-58, 16, 104], target: [2, 26, 0] },
  { p: 0.35, pos: [-46, 24, 128], target: [0, 18, 0] },
  { p: 0.43, pos: [-62, 26, 104], target: [0, 8, 2] },
  { p: 0.49, pos: [-64, 22, 70], target: [0, 6, 2] },
  { p: 0.54, pos: [-44, 14, 50], target: [0, 5, 4] },
  { p: 0.6, pos: [-16, 11, 44], target: [-2, 5, 4] },
  { p: 0.67, pos: [14, 11, 46], target: [0, 5, 2] },
  { p: 0.72, pos: [-6, 24, 72], target: [20, 3, 10] },
  { p: 0.79, pos: [16, 40, 104], target: [46, 2, 12] },
  { p: 0.87, pos: [36, 30, 88], target: [54, 1, 12] },
  { p: 1.0, pos: [30, 44, 112], target: [50, 1, 10] },
];

function catmull(p0: number, p1: number, p2: number, p3: number, t: number): number {
  return (
    0.5 *
    (2 * p1 +
      (-p0 + p2) * t +
      (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t +
      (-p0 + 3 * p1 - 3 * p2 + p3) * t * t * t)
  );
}

function sample(p: number, pick: (k: Key) => V3): [number, number, number] {
  const x = clamp01(p);
  let i = 0;
  while (i < KEYS.length - 2 && x > (KEYS[i + 1]?.p ?? 1)) i++;
  const k1 = KEYS[i] as Key;
  const k2 = KEYS[i + 1] as Key;
  const k0 = KEYS[Math.max(0, i - 1)] as Key;
  const k3 = KEYS[Math.min(KEYS.length - 1, i + 2)] as Key;
  const raw = clamp01((x - k1.p) / (k2.p - k1.p));
  const t = lerp(raw, raw * raw * (3 - 2 * raw), 0.55);
  const out: [number, number, number] = [0, 0, 0];
  for (let n = 0; n < 3; n++) {
    out[n] = catmull(pick(k0)[n] ?? 0, pick(k1)[n] ?? 0, pick(k2)[n] ?? 0, pick(k3)[n] ?? 0, t);
  }
  return out;
}

/**
 * Camera position and target. `intro` (0 → 1) is the arrival drift after loading: the camera
 * starts a little higher and further out and settles into the first frame.
 * A portrait screen backs the camera off along its view line.
 */
export function cameraAt(
  p: number,
  aspect: number,
  intro = 1,
): { pos: [number, number, number]; target: [number, number, number] } {
  const pos = sample(p, (k) => k.pos);
  const target = sample(p, (k) => k.target);
  const back = (1 + Math.max(0, 1.2 - aspect) * 0.22) * lerp(1.25, 1, easeOutCubic(intro));
  return {
    pos: [
      target[0] + (pos[0] - target[0]) * back,
      target[1] + (pos[1] - target[1]) * back,
      target[2] + (pos[2] - target[2]) * back,
    ],
    target,
  };
}

/** Lens: long and compressed from the air, wider as the camera comes down to the ground. */
export function fovAt(p: number, aspect: number): number {
  const base = lerp(28, 38, smoothstep(0.02, 0.22, p));
  return aspect < 0.85 ? base * 1.42 : base;
}

/** 0 → 1 across the scan phase. */
export const scanProgress = (p: number) => smoothstep(PHASE.scan[0], PHASE.scan[1], p);

/** World x of the scan sheet, sweeping across the debris mountain. */
export const scanPlaneX = (p: number) => lerp(-30, 30, scanProgress(p));

/** A piece's own 0 → 1 inside a phase: `order` (0 to 1) staggers its start. */
export function pieceT(p: number, phase: readonly [number, number], order: number, dur: number) {
  const span = phase[1] - phase[0];
  const start = phase[0] + clamp01(order) * (span - dur);
  return clamp01((p - start) / dur);
}

/** The pipeline stage being illustrated, 0–3 (capture, segment, propose, review). */
export function pipelineStage(p: number): number {
  if (p < PHASE.scan[0]) return 0;
  if (p < PHASE.scan[0] + (PHASE.scan[1] - PHASE.scan[0]) * 0.5) return 1;
  if (p < 0.67) return 2;
  return 3;
}
