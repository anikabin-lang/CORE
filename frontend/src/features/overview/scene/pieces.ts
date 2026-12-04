/**
 * The tower's controlled demolition, as a pure function of scroll progress (so it scrubs
 * both ways). Not floor by floor: the facade lets go first, scattered over the whole height;
 * then the whole structure sinks, leans and folds inward as one mass while its base is
 * crushed. Pieces break away as they reach the crush zone, joined by rubble, bent bars and
 * glass shards, and spread onto a debris mountain that grows over the footprint. After the
 * scan, the mountain is separated into recovered streams in the yard to the east.
 */

import * as THREE from "three";

import {
  PHASE,
  clamp01,
  easeInOutCubic,
  easeOutCubic,
  lerp,
  phaseT,
  pieceT,
  smoothstep,
} from "../choreography";

import { D, W, rng, type Building, type Category, type Kind, type PieceSpec } from "./building";
import type { DebrisMesh } from "./debris";

/** The debris mountain: an irregular mound over (and beyond) the footprint. */
export const MOUND = { x: 0, z: 1, rx: 23, rz: 19, peak: 16 };

/** Yard zones by category, with label anchors. */
export const ZONES = [
  { cat: 0, label: new THREE.Vector3(44, 9.5, -6) },
  { cat: 1, label: new THREE.Vector3(48, 4.5, 26) },
  { cat: 2, label: new THREE.Vector3(66, 3.5, 25) },
  { cat: 3, label: new THREE.Vector3(66, 4.2, 4) },
] as const;

const Y = new THREE.Vector3(0, 1, 0);
const X = new THREE.Vector3(1, 0, 0);
const Z = new THREE.Vector3(0, 0, 1);

/** A rotation taking the piece's longest local axis to `longTo` and its thinnest to `thinTo`. */
function orient(size: THREE.Vector3, longTo: THREE.Vector3, thinTo: THREE.Vector3) {
  const dims = [size.x, size.y, size.z];
  const idx = [0, 1, 2].sort((a, b) => (dims[a] ?? 0) - (dims[b] ?? 0));
  const thin = idx[0] ?? 0;
  const mid = idx[1] ?? 1;
  const long = idx[2] ?? 2;
  const img: THREE.Vector3[] = [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()];
  img[long] = longTo.clone();
  img[thin] = thinTo.clone();
  img[mid] = new THREE.Vector3().crossVectors(longTo, thinTo);
  const m = new THREE.Matrix4().makeBasis(img[0] ?? X, img[1] ?? Y, img[2] ?? Z);
  if (m.determinant() < 0) {
    img[mid]?.negate();
    m.makeBasis(img[0] ?? X, img[1] ?? Y, img[2] ?? Z);
  }
  return new THREE.Quaternion().setFromRotationMatrix(m);
}

const thinOf = (s: THREE.Vector3) => Math.min(s.x, s.y, s.z);
const midOf = (s: THREE.Vector3) => [s.x, s.y, s.z].sort((a, b) => a - b)[1] ?? 0;

const FACADE: ReadonlySet<Kind> = new Set(["glass", "frame", "tube", "board", "formwork", "prop"]);

interface Track {
  kind: Kind;
  cat: Category;
  mesh: number;
  slot: number;
  /** pieces of the tower start in it; debris appears in the crush zone */
  spawned: boolean;
  home: THREE.Vector3;
  homeQ: THREE.Quaternion;
  /** progress at which the piece breaks away */
  release: number;
  dur: number;
  /** outward kick for facade pieces */
  kick: THREE.Vector3;
  rest: THREE.Vector3;
  restQ: THREE.Quaternion;
  sort: THREE.Vector3;
  sortQ: THREE.Quaternion;
  orderS: number;
  now: THREE.Vector3;
}

const HEIGHT_SINK = 1.06;

interface Source {
  geometry: THREE.BufferGeometry;
  material: THREE.Material;
  count: number;
  castShadow: boolean;
}

export class Pieces {
  readonly meshes: THREE.InstancedMesh[];
  readonly tracks: Track[];
  private readonly height: number;

  constructor(building: Building, debris: DebrisMesh[], lite: boolean) {
    const r = rng(7);
    this.height = building.height;
    const all: Source[] = [...building.meshes, ...debris];
    this.meshes = all.map((b) => {
      const mesh = new THREE.InstancedMesh(b.geometry, b.material, Math.max(1, b.count));
      mesh.count = b.count;
      mesh.castShadow = b.castShadow && !lite;
      mesh.receiveShadow = true;
      mesh.frustumCulled = false;
      mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      return mesh;
    });

    const slots = all.map(() => 0);
    const specs: (PieceSpec & { spawned: boolean })[] = building.pieces.map((p) => ({
      ...p,
      spawned: false,
    }));
    debris.forEach((d, k) => {
      const mesh = building.meshes.length + k;
      for (let i = 0; i < d.count; i++) {
        specs.push({
          mesh,
          pos: new THREE.Vector3(),
          quat: new THREE.Quaternion(),
          storey: 0,
          kind: d.kind,
          cat: d.cat,
          size: d.size,
          spawned: true,
        });
      }
    });

    const [c0, c1] = PHASE.collapse;
    const span = c1 - c0;
    const H = this.height;
    const stack = new Map<string, number>();
    const next = (key: string) => {
      const n = stack.get(key) ?? 0;
      stack.set(key, n + 1);
      return n;
    };

    this.tracks = specs.map((spec) => {
      const slot = slots[spec.mesh] ?? 0;
      slots[spec.mesh] = slot + 1;
      const facade = !spec.spawned && FACADE.has(spec.kind);
      const isShard = spec.kind === "shard";

      // where it starts
      const home = spec.spawned
        ? new THREE.Vector3((r() - 0.5) * W * 0.9, 0, (r() - 0.5) * D * 0.9)
        : spec.pos.clone();
      if (spec.spawned && isShard) {
        // shards come from the facade line, at any height
        const side = Math.floor(r() * 4);
        const along = r() - 0.5;
        home.set(
          side < 2 ? along * W : (side === 2 ? -1 : 1) * (W / 2 + 0.3),
          2 + r() * (H - 10),
          side < 2 ? (side === 0 ? -1 : 1) * (D / 2 + 0.3) : along * D,
        );
      }
      const homeQ = spec.spawned
        ? new THREE.Quaternion().setFromEuler(new THREE.Euler(r() * 6, r() * 6, r() * 6))
        : spec.quat.clone();

      // when it breaks away
      let release: number;
      let dur: number;
      if (facade || isShard) {
        release = lerp(PHASE.facade[0], PHASE.facade[1] - 0.02, r());
        dur = 0.022 + r() * 0.012;
      } else if (spec.spawned) {
        // rubble and bars appear in the crush zone throughout the collapse
        release = c0 + span * (0.04 + Math.pow(r(), 0.8) * 0.82);
        dur = 0.03 + r() * 0.02;
      } else {
        // structure: released when the sinking mass carries it into the crush zone
        const t = Math.pow(Math.max(0, home.y - 3) / (H * HEIGHT_SINK), 1 / 1.7);
        release = c0 + span * (t * 0.8 + (r() - 0.5) * 0.025);
        dur = 0.026 + r() * 0.016 + (home.y / H) * 0.012;
      }

      const out = new THREE.Vector3(home.x, 0, home.z);
      if (out.lengthSq() < 1e-4) out.set(r() - 0.5, 0, r() - 0.5);
      out.normalize();
      const kick = out.clone().multiplyScalar(facade || isShard ? 0.6 + r() * 1.6 : 0);

      // where it comes to rest on the mountain
      const ring =
        facade || isShard ? 0.42 + r() * 0.36 : Math.sqrt(r()) * (spec.kind === "rubble" ? 1 : 0.8);
      const a =
        facade || isShard ? Math.atan2(out.z, out.x) + (r() - 0.5) * 0.9 : r() * Math.PI * 2;
      const rel = clamp01((release - PHASE.facade[0]) / (c1 - PHASE.facade[0]));
      const profile = Math.pow(Math.max(0, 1 - ring * ring), 1.15);
      const layer =
        facade || isShard ? 0.15 + 0.35 * r() : 0.2 + 0.8 * Math.pow(rel, 0.8) * (0.7 + 0.3 * r());
      const bumpy = 0.85 + 0.3 * Math.sin(a * 3 + 1.3) * Math.cos(a * 5);
      const rest = new THREE.Vector3(
        MOUND.x + Math.cos(a) * ring * MOUND.rx * (0.9 + 0.2 * r()),
        MOUND.peak * profile * layer * bumpy + thinOf(spec.size) / 2,
        MOUND.z + Math.sin(a) * ring * MOUND.rz * (0.9 + 0.2 * r()),
      );
      const lie = orient(spec.size, X, Y);
      const restQ = new THREE.Quaternion()
        .setFromAxisAngle(Y, r() * Math.PI * 2)
        .multiply(
          new THREE.Quaternion().setFromEuler(
            new THREE.Euler((r() - 0.5) * 0.9, 0, (r() - 0.5) * 0.9),
          ),
        )
        .multiply(spec.kind === "rubble" ? homeQ : lie);

      const { sort, sortQ } = sortPose(spec, next, r);
      const orderS = clamp01(([0.35, 0, 0.18, 0.5][spec.cat] ?? 0) + r() * 0.5);

      return {
        kind: spec.kind,
        cat: spec.cat,
        mesh: spec.mesh,
        slot,
        spawned: spec.spawned,
        home,
        homeQ,
        release,
        dur,
        kick,
        rest,
        restQ,
        sort,
        sortQ,
        orderS,
        now: home.clone(),
      };
    });
  }

  private readonly m4 = new THREE.Matrix4();
  private readonly q = new THREE.Quaternion();
  private readonly q2 = new THREE.Quaternion();
  private readonly e = new THREE.Euler();
  private readonly v = new THREE.Vector3();
  private readonly w = new THREE.Vector3();
  private readonly s = new THREE.Vector3();
  private readonly pivot = new THREE.Vector3(W * 0.35, 0, 0);

  /**
   * The standing structure at collapse time `tau` (0 → 1): it sinks (base first), leans
   * toward +x and folds, the top more than the bottom.
   */
  private structure(
    home: THREE.Vector3,
    homeQ: THREE.Quaternion,
    tau: number,
    pos: THREE.Vector3,
    q: THREE.Quaternion,
  ) {
    const H = this.height;
    const sink = H * HEIGHT_SINK * Math.pow(tau, 1.7);
    const lean = -0.16 * smoothstep(0.05, 0.75, tau) * Math.sqrt(clamp01(home.y / H));
    const twist = 0.05 * smoothstep(0.2, 0.9, tau) * (home.y / H);
    this.q2.setFromEuler(this.e.set(0, twist, lean));
    pos.copy(home).sub(this.pivot).applyQuaternion(this.q2).add(this.pivot);
    // fold inward: the mass draws toward the core as it drops
    const fold = 0.12 * smoothstep(0.15, 1, tau);
    pos.x *= 1 - fold;
    pos.z *= 1 - fold;
    pos.y -= sink;
    q.copy(this.q2).multiply(homeQ);
  }

  update(p: number) {
    const [c0, c1] = PHASE.collapse;
    const tauNow = clamp01((p - c0) / (c1 - c0));
    for (const tr of this.tracks) {
      const pos = this.v;
      const q = this.q;
      let scale = 1;
      const tS = pieceT(p, PHASE.sort, tr.orderS, 0.05);
      if (tS > 0) {
        // recovery: lifted off the mountain and set down in its stream
        const e = easeInOutCubic(tS);
        arc(tr.rest, tr.sort, 5, e, pos);
        q.slerpQuaternions(tr.restQ, tr.sortQ, smoothstep(0.1, 0.9, tS));
      } else if (p < tr.release) {
        if (tr.spawned) {
          scale = 0;
          pos.copy(tr.home);
          q.copy(tr.homeQ);
        } else {
          this.structure(tr.home, tr.homeQ, tauNow, pos, q);
        }
      } else {
        // broken away: from where it was when it let go, down onto the mountain
        const e = clamp01((p - tr.release) / tr.dur);
        const tauR = clamp01((tr.release - c0) / (c1 - c0));
        const start = this.w;
        if (tr.spawned) {
          start.copy(tr.home);
          start.y = tr.kind === "shard" ? tr.home.y : Math.max(1.5, MOUND.peak * 0.5 * tauR) + 1;
          q.copy(tr.homeQ);
          scale = smoothstep(0, 0.18, e);
        } else {
          this.structure(tr.home, tr.homeQ, tauR, start, q);
        }
        const fall = e * e; // accelerating drop
        const drift = easeOutCubic(e);
        const hop = tr.kick.lengthSq() > 0 ? 0.35 : 0.2;
        pos.set(
          lerp(start.x + tr.kick.x * drift, tr.rest.x, drift),
          lerp(start.y, tr.rest.y, fall) + Math.sin(e * Math.PI) * hop,
          lerp(start.z + tr.kick.z * drift, tr.rest.z, drift),
        );
        this.q2.copy(q);
        q.slerpQuaternions(this.q2, tr.restQ, smoothstep(0.15, 0.95, e));
      }
      tr.now.copy(pos);
      this.m4.compose(pos, q, this.s.set(scale, scale, scale));
      this.meshes[tr.mesh]?.setMatrixAt(tr.slot, this.m4);
    }
    this.meshes.forEach((m) => (m.instanceMatrix.needsUpdate = true));
  }

  /** How strongly the collapse is throwing up dust right now (0 → 1). */
  dustAt(p: number): number {
    const t = phaseT(p, PHASE.dust);
    return smoothstep(0, 0.12, t) * (1 - smoothstep(0.45, 1, t));
  }

  /** Well-placed pieces on the surface of the mountain, to anchor the scan callouts. */
  anchors(): { track: Track; cat: number; kind: string }[] {
    const wanted: [number, Kind][] = [
      [0, "slab"],
      [1, "beam"],
      [0, "rubble"],
      [3, "frame"],
      [1, "rebar"],
      [2, "formwork"],
    ];
    const used = new Set<Track>();
    return wanted.flatMap(([cat, kind], n) => {
      const slot = -18 + n * 7;
      const pool = this.tracks
        .filter((t) => t.cat === cat && t.kind === kind && !used.has(t) && t.rest.z > MOUND.z - 2)
        .sort(
          (a, b) =>
            Math.abs(a.rest.x - slot) -
            a.rest.y * 1.2 -
            (Math.abs(b.rest.x - slot) - b.rest.y * 1.2),
        );
      const t = pool[0];
      if (!t) return [];
      used.add(t);
      return [{ track: t, cat, kind }];
    });
  }
}

function arc(p0: THREE.Vector3, p3: THREE.Vector3, lift: number, t: number, out: THREE.Vector3) {
  const top = Math.max(p0.y, p3.y) + lift;
  const u = 1 - t;
  const c1x = lerp(p0.x, p3.x, 0.15);
  const c1z = lerp(p0.z, p3.z, 0.15);
  const c2x = lerp(p0.x, p3.x, 0.85);
  const c2z = lerp(p0.z, p3.z, 0.85);
  out.set(
    u * u * u * p0.x + 3 * u * u * t * c1x + 3 * u * t * t * c2x + t * t * t * p3.x,
    u * u * u * p0.y + 3 * u * u * t * top + 3 * u * t * t * top + t * t * t * p3.y,
    u * u * u * p0.z + 3 * u * u * t * c1z + 3 * u * t * t * c2z + t * t * t * p3.z,
  );
  return out;
}

/** Where a piece ends up in the recovery yard, organised as its material stream. */
function sortPose(
  spec: PieceSpec,
  next: (key: string) => number,
  r: () => number,
): { sort: THREE.Vector3; sortQ: THREE.Quaternion } {
  const flatX = orient(spec.size, X, Y);
  const flatZ = orient(spec.size, Z, Y);
  const thin = thinOf(spec.size);
  if (spec.cat === 0) {
    // concrete: one broad aggregate heap, coarse pieces low, rubble over them
    const a = r() * Math.PI * 2;
    const rad = Math.sqrt(r());
    const coarse = spec.kind !== "rubble";
    const h = 7.5 * Math.pow(1 - rad * rad, 1.05) * (coarse ? 0.25 + 0.5 * r() : 0.55 + 0.45 * r());
    const q = new THREE.Quaternion()
      .setFromAxisAngle(Y, r() * Math.PI * 2)
      .multiply(
        new THREE.Quaternion().setFromEuler(
          new THREE.Euler((r() - 0.5) * 0.6, 0, (r() - 0.5) * 0.6),
        ),
      )
      .multiply(
        coarse
          ? flatX
          : new THREE.Quaternion().setFromEuler(new THREE.Euler(r() * 6, r() * 6, r() * 6)),
      );
    return {
      sort: new THREE.Vector3(
        44 + Math.cos(a) * rad * 12,
        h + thin / 2,
        -6 + Math.sin(a) * rad * 9,
      ),
      sortQ: q,
    };
  }
  if (spec.cat === 1) {
    if (spec.kind === "rebar") {
      // bars bundled on bearers
      const n = next("rebar");
      const bundle = Math.floor(n / 20);
      return {
        sort: new THREE.Vector3(
          57 + (bundle % 2) * 3.4,
          0.3 + (n % 20) * 0.045,
          24 + Math.floor(bundle / 2) * 1.6,
        ),
        sortQ: new THREE.Quaternion().setFromAxisAngle(Y, (r() - 0.5) * 0.15).multiply(flatX),
      };
    }
    const key = spec.kind === "beam" ? "beam" : spec.kind === "column" ? "column" : "tube";
    const cx = key === "beam" ? 50 : key === "column" ? 42 : 44;
    const cz = key === "tube" ? 33 : 24;
    const rows = key === "tube" ? 18 : 16;
    const pitch = key === "tube" ? 0.12 : 0.5;
    const layerH = key === "tube" ? 0.06 : 0.47;
    const n = next(`steel-${key}`);
    return {
      sort: new THREE.Vector3(
        cx,
        0.25 + Math.floor(n / rows) * layerH + thin / 2,
        cz - ((rows - 1) * pitch) / 2 + (n % rows) * pitch,
      ),
      sortQ: flatX,
    };
  }
  if (spec.cat === 2) {
    const key = spec.kind === "formwork" ? "formwork" : "linear";
    const n = next(`timber-${key}`);
    const per = key === "formwork" ? 24 : 34;
    const stack = Math.floor(n / per);
    return {
      sort: new THREE.Vector3(
        (key === "formwork" ? 63 : 68) + (stack % 2) * 3,
        0.18 + (n % per) * (key === "formwork" ? 0.03 : 0.07) + thin / 2,
        22 + Math.floor(stack / 2) * 3.4,
      ),
      sortQ: key === "formwork" ? flatX : flatZ,
    };
  }
  // glass and other: panes upright in stillages, frames stacked, shards in a skip
  if (spec.kind === "glass") {
    const n = next("glass");
    const rack = Math.floor(n / 14);
    const k = n % 14;
    const side = k % 2 ? 1 : -1;
    const lean = new THREE.Quaternion().setFromAxisAngle(Z, side * 0.12);
    return {
      sort: new THREE.Vector3(
        61 + (rack % 3) * 4.4 + side * (0.3 + Math.floor(k / 2) * 0.06),
        midOf(spec.size) / 2 + 0.17,
        4 + Math.floor(rack / 3) * 3.8,
      ),
      sortQ: lean.multiply(orient(spec.size, Z, X)),
    };
  }
  if (spec.kind === "shard") {
    return {
      sort: new THREE.Vector3(68 + (r() - 0.5) * 4.2, 0.3 + r() * 1.3, -3 + (r() - 0.5) * 1.8),
      sortQ: new THREE.Quaternion().setFromEuler(new THREE.Euler(r() * 6, r() * 6, r() * 6)),
    };
  }
  const n = next("frame");
  const stack = Math.floor(n / 14);
  return {
    sort: new THREE.Vector3(
      60 + (stack % 3) * 3.4,
      0.16 + (n % 14) * 0.17 + thin / 2,
      13 + Math.floor(stack / 3) * 3.4,
    ),
    sortQ: flatX,
  };
}
