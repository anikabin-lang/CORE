/**
 * Site kit: plant and site furniture built at real scale (metres), placed with a transform
 * and merged by material, so a whole construction site costs a few dozen draw calls.
 */

import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

import { metricUV } from "./materials";

export class Kit {
  private readonly parts = new Map<THREE.Material, THREE.BufferGeometry[]>();
  private readonly stack: THREE.Matrix4[] = [new THREE.Matrix4()];

  private get top() {
    return this.stack[this.stack.length - 1] ?? new THREE.Matrix4();
  }

  /** Place children at (x, y, z) rotated by `yaw` around the vertical axis. */
  at(x: number, y: number, z: number, yaw: number, children: () => void) {
    const m = new THREE.Matrix4().compose(
      new THREE.Vector3(x, y, z),
      new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), yaw),
      new THREE.Vector3(1, 1, 1),
    );
    this.stack.push(this.top.clone().multiply(m));
    children();
    this.stack.pop();
  }

  add(material: THREE.Material, geometry: THREE.BufferGeometry, local?: THREE.Matrix4) {
    const g = geometry.index ? geometry.toNonIndexed() : geometry;
    if (g !== geometry) geometry.dispose();
    if (local) g.applyMatrix4(local);
    g.applyMatrix4(this.top);
    if (!g.getAttribute("uv")) {
      g.setAttribute(
        "uv",
        new THREE.BufferAttribute(new Float32Array(g.getAttribute("position").count * 2), 2),
      );
    }
    const list = this.parts.get(material) ?? [];
    list.push(g);
    this.parts.set(material, list);
  }

  box(
    material: THREE.Material,
    w: number,
    h: number,
    d: number,
    x: number,
    y: number,
    z: number,
    rot?: THREE.Euler,
  ) {
    this.add(
      material,
      new THREE.BoxGeometry(w, h, d),
      new THREE.Matrix4().compose(
        new THREE.Vector3(x, y, z),
        new THREE.Quaternion().setFromEuler(rot ?? new THREE.Euler()),
        new THREE.Vector3(1, 1, 1),
      ),
    );
  }

  cyl(
    material: THREE.Material,
    r: number,
    len: number,
    x: number,
    y: number,
    z: number,
    rot: THREE.Euler,
    seg = 14,
  ) {
    this.add(
      material,
      new THREE.CylinderGeometry(r, r, len, seg),
      new THREE.Matrix4().compose(
        new THREE.Vector3(x, y, z),
        new THREE.Quaternion().setFromEuler(rot),
        new THREE.Vector3(1, 1, 1),
      ),
    );
  }

  /** Merge into one mesh per material. `tiles` sets metric UVs for textured materials. */
  build(tiles: Map<THREE.Material, number>, shadows: boolean): THREE.Group {
    const group = new THREE.Group();
    for (const [material, list] of this.parts) {
      let g = mergeGeometries(list) ?? new THREE.BufferGeometry();
      list.forEach((p) => p.dispose());
      const tile = tiles.get(material);
      if (tile) g = metricUV(g, tile);
      const mesh = new THREE.Mesh(g, material);
      mesh.castShadow = shadows;
      mesh.receiveShadow = true;
      group.add(mesh);
    }
    this.parts.clear();
    return group;
  }
}

export interface PlantMats {
  yellow: THREE.Material;
  white: THREE.Material;
  grey: THREE.Material;
  rubber: THREE.Material;
  glass: THREE.Material;
  steel: THREE.Material;
  galvanised: THREE.Material;
  concreteFoot?: THREE.Material;
}

const E = (x = 0, y = 0, z = 0) => new THREE.Euler(x, y, z);
const WHEEL = E(Math.PI / 2, 0, 0);

function wheels(k: Kit, m: PlantMats, xs: number[], track: number, r: number, w: number) {
  for (const x of xs)
    for (const s of [-1, 1]) {
      k.cyl(m.rubber, r, w, x, r, (s * track) / 2, WHEEL, 18);
      k.cyl(m.galvanised, r * 0.5, w + 0.02, x, r, (s * track) / 2, WHEEL, 10);
    }
}

/** A 20-tonne tracked excavator, boom raised toward +x. */
export function excavator(k: Kit, m: PlantMats) {
  for (const s of [-1, 1]) {
    k.box(m.rubber, 4.4, 0.85, 0.62, 0, 0.42, s * 1.25);
    k.cyl(m.rubber, 0.42, 0.62, 2.2, 0.42, s * 1.25, WHEEL);
    k.cyl(m.rubber, 0.42, 0.62, -2.2, 0.42, s * 1.25, WHEEL);
  }
  k.box(m.grey, 2.4, 0.5, 1.9, 0, 0.95, 0);
  k.box(m.yellow, 3.0, 1.1, 2.5, -0.4, 1.75, 0);
  k.box(m.grey, 0.75, 1.05, 2.5, -2.05, 1.7, 0);
  k.box(m.yellow, 1.05, 1.65, 0.95, 0.65, 2.95, 0.72);
  k.box(m.glass, 1.08, 1.0, 0.98, 0.7, 3.1, 0.72);
  k.box(m.grey, 0.5, 0.6, 0.5, -1.2, 2.55, -0.6);
  // boom and arm
  k.box(m.yellow, 5.8, 0.55, 0.5, 2.9, 3.7, -0.2, E(0, 0, 0.58));
  k.box(m.yellow, 3.4, 0.42, 0.4, 6.15, 3.9, -0.2, E(0, 0, -1.05));
  k.cyl(m.galvanised, 0.08, 3.6, 2.6, 3.25, -0.2, E(0, 0, -0.98), 8);
  k.box(m.grey, 1.0, 0.85, 1.1, 7.05, 2.25, -0.2, E(0, 0, 0.5));
}

/** A rigid three-axle tipper, cab toward +x. */
export function dumpTruck(k: Kit, m: PlantMats, body: THREE.Material) {
  k.box(m.grey, 7.6, 0.5, 2.1, 0, 1.15, 0);
  k.box(m.white, 2.1, 2.3, 2.45, 3.05, 2.25, 0);
  k.box(m.glass, 0.1, 1.0, 2.2, 4.11, 2.8, 0);
  k.box(m.glass, 1.4, 0.8, 2.47, 3.2, 2.85, 0);
  k.box(body, 5.0, 1.5, 2.45, -0.95, 2.2, 0);
  k.box(m.grey, 4.7, 0.08, 2.2, -0.95, 2.97, 0);
  wheels(k, m, [3.05, -1.0, -2.45], 2.05, 0.53, 0.42);
}

/** The mixer's drum, along +y: tilt and place it with `MIXER_DRUM`. */
export function mixerDrum(): THREE.BufferGeometry {
  const profile = [
    [0.2, -2.2],
    [0.95, -1.9],
    [1.25, -0.6],
    [1.2, 0.6],
    [0.75, 1.9],
    [0.35, 2.3],
  ].map(([r, y]) => new THREE.Vector2(r, y));
  return new THREE.LatheGeometry(profile, 20);
}
/** Where the drum sits on the mixer truck, and its tilt toward the cab. */
export const MIXER_DRUM = { pos: new THREE.Vector3(-1.0, 2.75, 0), tilt: Math.PI / 2 - 0.2 };

/** A truck-mounted concrete mixer, drum tilted toward the cab (left off to turn it apart). */
export function mixerTruck(k: Kit, m: PlantMats, withDrum = true) {
  k.box(m.grey, 7.8, 0.5, 2.1, 0, 1.15, 0);
  k.box(m.white, 2.1, 2.3, 2.45, 3.1, 2.25, 0);
  k.box(m.glass, 0.1, 1.0, 2.2, 4.16, 2.8, 0);
  if (withDrum)
    k.add(
      m.white,
      mixerDrum(),
      new THREE.Matrix4().compose(
        MIXER_DRUM.pos,
        new THREE.Quaternion().setFromEuler(E(0, 0, MIXER_DRUM.tilt)),
        new THREE.Vector3(1, 1, 1),
      ),
    );
  k.box(m.grey, 0.4, 1.5, 0.6, -3.55, 2.1, 0, E(0, 0, 0.5));
  wheels(k, m, [3.1, -1.0, -2.4], 2.05, 0.53, 0.42);
}

/** A truck-mounted concrete pump with its boom folded for travel. */
export function pumpTruck(k: Kit, m: PlantMats) {
  k.box(m.grey, 10, 0.55, 2.2, 0, 1.2, 0);
  k.box(m.white, 2.2, 2.3, 2.45, 4.1, 2.25, 0);
  k.box(m.glass, 0.1, 1.0, 2.2, 5.21, 2.8, 0);
  k.box(m.yellow, 2.4, 1.3, 2.3, 1.6, 2.1, 0);
  for (let i = 0; i < 3; i++)
    k.box(m.yellow, 8.6 - i * 0.6, 0.42, 0.42, -0.6 + i * 0.3, 2.95 + i * 0.46, 0);
  for (const s of [-1, 1]) k.box(m.galvanised, 0.25, 0.25, 2.2, 1.2, 1.0, s * 1.6, E(0, 0, 0));
  wheels(k, m, [4.1, -1.4, -2.8, -4.2], 2.1, 0.53, 0.42);
}

/** An all-terrain mobile crane, boom raised. */
export function mobileCrane(k: Kit, m: PlantMats) {
  k.box(m.yellow, 12, 1.3, 2.7, 0, 1.55, 0);
  k.box(m.yellow, 2.2, 1.8, 2.6, 5.2, 2.9, 0);
  k.box(m.glass, 0.1, 0.9, 2.3, 6.31, 3.2, 0);
  for (const x of [-4.5, 3.8])
    for (const s of [-1, 1]) {
      k.box(m.galvanised, 0.3, 0.3, 3.2, x, 1.0, s * 2.6);
      k.box(m.grey, 0.7, 0.12, 0.7, x, 0.06, s * 4.0);
      k.box(m.galvanised, 0.25, 1.0, 0.25, x, 0.55, s * 4.0);
    }
  k.box(m.yellow, 4, 1.6, 2.4, -2.2, 3.0, 0);
  k.box(m.grey, 1.4, 1.4, 2.4, -4.4, 3.0, 0);
  k.box(m.glass, 1.2, 1.2, 0.9, -0.1, 3.3, 1.2);
  const angle = 0.95;
  const sections = [1.0, 0.82, 0.66, 0.52];
  sections.forEach((s, i) => {
    const len = 9.5;
    const start = i * (len - 1.6);
    const cx = -1.5 + Math.cos(angle) * (start + len / 2);
    const cy = 3.6 + Math.sin(angle) * (start + len / 2);
    k.box(m.yellow, len, s, s * 0.8, cx, cy, 0, E(0, 0, angle));
  });
  const tip = new THREE.Vector3(-1.5 + Math.cos(angle) * 34, 3.6 + Math.sin(angle) * 34, 0);
  k.box(m.steel, 0.03, tip.y - 9, 0.03, tip.x, (tip.y + 9) / 2, 0);
  k.box(m.yellow, 0.5, 0.8, 0.4, tip.x, 8.6, 0);
  wheels(k, m, [4.2, 2.6, -2.6, -4.2], 2.4, 0.62, 0.55);
}

/** A flat-top tower crane: lattice mast, jib toward +x, counter-jib with ballast. */
export function towerCrane(k: Kit, m: PlantMats, mastH: number, jibLen: number) {
  for (const [sx, sz] of [
    [-0.9, -0.9],
    [0.9, -0.9],
    [0.9, 0.9],
    [-0.9, 0.9],
  ] as const)
    k.box(m.yellow, 0.18, mastH, 0.18, sx, mastH / 2, sz);
  for (let y = 1.3; y < mastH - 1; y += 2.6)
    for (const s of [-0.9, 0.9]) {
      k.box(m.yellow, 1.8, 0.1, 0.1, 0, y, s);
      k.box(m.yellow, 0.1, 0.1, 1.8, s, y, 0);
      k.box(m.yellow, 0.08, 3.1, 0.08, 0, y + 1.3, s, E(0, 0, s > 0 ? 0.6 : -0.6));
      k.box(m.yellow, 0.08, 3.1, 0.08, s, y + 1.3, 0, E(s > 0 ? 0.6 : -0.6, 0, 0));
    }
  k.box(m.concreteFoot ?? m.grey, 5, 1.2, 5, 0, 0.6, 0);
  const jy = mastH + 1.2;
  for (const dz of [-0.6, 0.6]) k.box(m.yellow, jibLen, 0.13, 0.13, jibLen / 2 - 2, jy, dz);
  k.box(m.yellow, jibLen, 0.13, 0.13, jibLen / 2 - 2, jy + 1.4, 0);
  for (let x = 0; x < jibLen - 3; x += 1.9) {
    k.box(m.yellow, 0.07, 1.55, 0.07, x, jy + 0.7, -0.3, E(0.42, 0, 0));
    k.box(m.yellow, 0.07, 1.55, 0.07, x, jy + 0.7, 0.3, E(-0.42, 0, 0));
  }
  k.box(m.yellow, 15, 0.16, 1.0, -9.5, jy, 0);
  k.box(m.grey, 3.4, 2.4, 1.8, -15, jy - 0.4, 0);
  k.box(m.yellow, 2.4, 2.4, 2.3, 1.7, jy - 2.0, 1.5);
  k.box(m.glass, 0.1, 1.4, 2.0, 2.92, jy - 1.8, 1.5);
  // trolley, rope, hook block
  const tx = jibLen * 0.62;
  k.box(m.grey, 1.3, 0.6, 1.5, tx, jy - 0.4, 0);
  k.box(m.steel, 0.03, jy - 22, 0.03, tx, (jy + 22) / 2, 0);
  k.box(m.yellow, 0.6, 0.9, 0.4, tx, 21.6, 0);
}

/** A 20 ft shipping container used as site storage: ribbed sides, doors at −x. */
export function container(k: Kit, mat: THREE.Material, dark: THREE.Material) {
  k.box(mat, 6.06, 2.59, 2.44, 0, 1.295, 0);
  for (let x = -2.7; x <= 2.7; x += 0.3)
    for (const s of [-1, 1]) k.box(mat, 0.1, 2.3, 0.06, x, 1.295, s * 1.245);
  k.box(dark, 0.05, 2.4, 2.3, -3.04, 1.3, 0);
  for (const z of [-0.55, 0.55]) k.box(dark, 0.06, 2.3, 0.04, -3.07, 1.3, z);
}

/** A two-storey stack of site cabins with windows and an external stair. */
export function cabins(k: Kit, wall: THREE.Material, glass: THREE.Material, rail: THREE.Material) {
  for (let lvl = 0; lvl < 2; lvl++)
    for (let i = 0; i < 3; i++) {
      const x = i * 6.1;
      const y = lvl * 2.85;
      k.box(wall, 6, 2.8, 2.6, x, y + 1.4, 0);
      for (const wx of [-1.6, 0.4, 2.0]) k.box(glass, 1.1, 0.95, 0.04, x + wx, y + 1.65, 1.32);
    }
  for (let s = 0; s < 12; s++) k.box(rail, 1.0, 0.06, 0.28, -3.6, 0.2 + s * 0.24, 1.0 - s * 0.24);
  k.box(rail, 1.1, 0.05, 1.4, -3.6, 2.85, -1.5);
  k.box(rail, 18.5, 0.05, 1.2, 6.1, 2.85, 1.95);
  for (let x = -3; x <= 15.2; x += 1.6) k.box(rail, 0.05, 1.0, 0.05, x, 3.35, 2.5);
  k.box(rail, 18.5, 0.05, 0.05, 6.1, 3.85, 2.5);
}

/** A loaded pallet of cement bags. */
export function bagPallet(k: Kit, wood: THREE.Material, bags: THREE.Material) {
  for (const z of [-0.45, 0, 0.45]) k.box(wood, 1.2, 0.1, 0.12, 0, 0.05, z);
  for (const x of [-0.5, -0.17, 0.17, 0.5]) k.box(wood, 0.1, 0.02, 1.0, x, 0.11, 0);
  for (let l = 0; l < 4; l++)
    for (const x of [-0.3, 0.3]) k.box(bags, 0.58, 0.16, 0.95, x, 0.21 + l * 0.17, 0);
}

/** A stack of concrete pipes, three, two, one. */
export function pipes(k: Kit, concrete: THREE.Material) {
  const ring = [
    new THREE.Vector2(0.5, -1.25),
    new THREE.Vector2(0.62, -1.25),
    new THREE.Vector2(0.62, 1.25),
    new THREE.Vector2(0.5, 1.25),
    new THREE.Vector2(0.5, -1.25),
  ];
  const rows = [3, 2, 1];
  rows.forEach((n, row) => {
    for (let i = 0; i < n; i++) {
      const z = (i - (n - 1) / 2) * 1.26;
      k.add(
        concrete,
        new THREE.LatheGeometry(ring, 20),
        new THREE.Matrix4().compose(
          new THREE.Vector3(0, 0.62 + row * 1.08, z),
          new THREE.Quaternion().setFromEuler(E(0, 0, Math.PI / 2)),
          new THREE.Vector3(1, 1, 1),
        ),
      );
    }
  });
}

/** A bundle of 12 m reinforcing bars on timber bearers. */
export function rebarBundle(k: Kit, bar: THREE.Material, wood: THREE.Material) {
  for (const x of [-4, 0, 4]) k.box(wood, 0.15, 0.15, 1.4, x, 0.075, 0);
  for (let i = 0; i < 18; i++) {
    const row = Math.floor(i / 6);
    k.cyl(bar, 0.016, 12, 0, 0.18 + row * 0.04, -0.15 + (i % 6) * 0.06, E(0, 0, Math.PI / 2), 5);
  }
}

/** Sawn timber in a stack with spacer battens. */
export function timberStack(k: Kit, wood: THREE.Material) {
  for (let l = 0; l < 6; l++) {
    for (let i = 0; i < 8; i++) k.box(wood, 4.8, 0.1, 0.15, 0, 0.12 + l * 0.14, -0.6 + i * 0.17);
    for (const x of [-2, 0, 2]) k.box(wood, 0.05, 0.04, 1.4, x, 0.19 + l * 0.14, 0);
  }
}

/** A stack of plywood sheets on bearers. */
export function plywoodStack(k: Kit, ply: THREE.Material, wood: THREE.Material, sheets = 40) {
  for (const x of [-0.9, 0, 0.9]) k.box(wood, 0.1, 0.1, 1.3, x, 0.05, 0);
  k.box(ply, 2.44, sheets * 0.018, 1.22, 0, 0.1 + (sheets * 0.018) / 2, 0);
}

/** A run of precast concrete barriers along +x. */
export function jerseyBarriers(k: Kit, concrete: THREE.Material, n: number) {
  const s = new THREE.Shape();
  s.moveTo(-0.3, 0);
  s.lineTo(0.3, 0);
  s.lineTo(0.24, 0.08);
  s.lineTo(0.1, 0.25);
  s.lineTo(0.08, 0.81);
  s.lineTo(-0.08, 0.81);
  s.lineTo(-0.1, 0.25);
  s.lineTo(-0.24, 0.08);
  s.closePath();
  for (let i = 0; i < n; i++) {
    const g = new THREE.ExtrudeGeometry(s, { depth: 3.7, bevelEnabled: false });
    k.add(
      concrete,
      g,
      new THREE.Matrix4().compose(
        new THREE.Vector3(i * 3.8 - 1.85, 0, 0),
        new THREE.Quaternion().setFromEuler(E(0, Math.PI / 2, 0)),
        new THREE.Vector3(1, 1, 1),
      ),
    );
  }
}

/** Temporary mesh fencing along +x: panels, frames and concrete feet. */
export function fence(
  k: Kit,
  mesh: THREE.Material,
  frame: THREE.Material,
  foot: THREE.Material,
  length: number,
) {
  const n = Math.max(1, Math.round(length / 3.5));
  const w = length / n;
  for (let i = 0; i < n; i++) {
    const x = -length / 2 + w * (i + 0.5);
    k.add(
      mesh,
      new THREE.PlaneGeometry(w - 0.08, 1.9),
      new THREE.Matrix4().makeTranslation(x, 1.1, 0),
    );
    k.box(frame, w, 0.04, 0.04, x, 2.05, 0);
    k.box(frame, w, 0.04, 0.04, x, 0.15, 0);
    k.box(frame, 0.04, 2.0, 0.04, x - w / 2, 1.1, 0);
    k.box(foot, 0.65, 0.14, 0.22, x - w / 2, 0.07, 0);
  }
}

/** A run of site hoarding along +x. */
export function hoarding(k: Kit, board: THREE.Material, post: THREE.Material, length: number) {
  k.box(board, length, 2.4, 0.04, 0, 1.2, 0);
  for (let x = -length / 2; x <= length / 2; x += 2.4) k.box(post, 0.09, 2.5, 0.09, x, 1.25, -0.08);
}

/** A section of exposed foundations: pile caps with rebar starters. */
export function foundations(k: Kit, concrete: THREE.Material, bar: THREE.Material) {
  for (let i = 0; i < 4; i++)
    for (let j = 0; j < 3; j++) {
      const x = i * 6;
      const z = j * 6;
      k.box(concrete, 2.2, 0.9, 2.2, x, 0.45, z);
      for (const dx of [-0.6, 0, 0.6])
        for (const dz of [-0.6, 0.6]) k.cyl(bar, 0.016, 1.6, x + dx, 1.7, z + dz, E(), 5);
    }
  k.box(concrete, 20, 0.25, 0.6, 9, 0.12, 6);
}

/**
 * Green debris netting along +x, tied to the fence: one sheet per bay, bellied a little
 * between the posts, sagging at the top edge and gathered into soft vertical folds.
 */
export function netting(k: Kit, net: THREE.Material, length: number, height = 1.9, bay = 3.5) {
  const n = Math.max(1, Math.round(length / bay));
  const w = length / n;
  for (let i = 0; i < n; i++) {
    const g = new THREE.PlaneGeometry(w - 0.04, height, 10, 4);
    const pos = g.getAttribute("position");
    const folds = 4 + (i % 3);
    for (let v = 0; v < pos.count; v++) {
      const u = pos.getX(v) / (w - 0.04) + 0.5; // 0 → 1 across the bay
      const t = pos.getY(v) / height + 0.5; // 0 at the foot, 1 at the top
      const belly = Math.sin(u * Math.PI);
      pos.setZ(v, belly * 0.09 + Math.sin(u * Math.PI * folds + i) * 0.025 * (1 - t * 0.6));
      pos.setY(v, pos.getY(v) - belly * 0.05 * t);
    }
    g.computeVertexNormals();
    k.add(
      net,
      g,
      new THREE.Matrix4().makeTranslation(-length / 2 + w * (i + 0.5), 0.1 + height / 2, 0.06),
    );
  }
}

/** A stockpile: an oval mound with a lumpy surface, highest a little off centre. */
export function mound(rx: number, rz: number, h: number, seed: number): THREE.BufferGeometry {
  const rings = 9;
  const segs = 28;
  const pts: number[] = [];
  const idx: number[] = [];
  let s = seed;
  const rand = () => ((s = (s * 16807) % 2147483647) - 1) / 2147483646;
  const bumps = Array.from({ length: segs }, () => 0.85 + rand() * 0.3);
  pts.push(0.12 * rx, h, -0.08 * rz);
  for (let ri = 1; ri <= rings; ri++) {
    const f = ri / rings;
    for (let si = 0; si < segs; si++) {
      const a = (si / segs) * Math.PI * 2;
      const edge = bumps[si] ?? 1;
      const r = f * edge;
      // angle of repose: steep sides, a rounded crest
      const y = h * Math.pow(1 - f, 0.9) * (1 - f * f * 0.15) + (rand() - 0.5) * 0.06 * h * (1 - f);
      pts.push(Math.cos(a) * r * rx, Math.max(0, y), Math.sin(a) * r * rz);
    }
  }
  for (let si = 0; si < segs; si++) idx.push(0, 1 + ((si + 1) % segs), 1 + si);
  for (let ri = 1; ri < rings; ri++)
    for (let si = 0; si < segs; si++) {
      const a = 1 + (ri - 1) * segs + si;
      const b = 1 + (ri - 1) * segs + ((si + 1) % segs);
      const c = a + segs;
      const d = b + segs;
      idx.push(a, b, d, a, d, c);
    }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
  g.setIndex(idx);
  return g;
}

/** A pallet of dense concrete blocks, five courses, wrapped tight. */
export function blockPallet(k: Kit, wood: THREE.Material, blocks: THREE.Material) {
  for (const z of [-0.45, 0, 0.45]) k.box(wood, 1.2, 0.12, 0.12, 0, 0.06, z);
  k.box(wood, 1.2, 0.02, 1.0, 0, 0.13, 0);
  for (let l = 0; l < 5; l++)
    for (const x of [-0.33, 0.12])
      for (const z of [-0.33, 0, 0.33])
        k.box(blocks, 0.44, 0.215, 0.3, x + 0.1, 0.25 + l * 0.22, z);
}

/** Empty pallets, stacked. */
export function palletStack(k: Kit, wood: THREE.Material, n: number) {
  for (let l = 0; l < n; l++) {
    const y = l * 0.145;
    for (const z of [-0.45, 0, 0.45]) k.box(wood, 1.2, 0.1, 0.12, 0, y + 0.05, z);
    for (const x of [-0.5, -0.17, 0.17, 0.5]) k.box(wood, 0.1, 0.022, 1.0, x, y + 0.11, 0);
  }
}

/** Formwork: faced panels on edge in a rack, and a pile of soldiers. */
export function formwork(k: Kit, face: THREE.Material, steel: THREE.Material) {
  for (let i = 0; i < 9; i++) k.box(face, 0.08, 2.4, 1.2, -1.6 + i * 0.22, 1.24, 0, E(0, 0, 0.12));
  k.box(steel, 3.0, 0.08, 0.08, -0.6, 0.04, -0.7);
  k.box(steel, 3.0, 0.08, 0.08, -0.6, 0.04, 0.7);
  for (let i = 0; i < 6; i++)
    k.box(steel, 0.12, 0.12, 2.7, 2.4, 0.06 + Math.floor(i / 3) * 0.12, -0.25 + (i % 3) * 0.25);
}

/** A three-sided storage bay of interlocking concrete blocks, open toward +z. */
export function bay(k: Kit, blocks: THREE.Material, width: number, depth: number, courses = 3) {
  const B = 1.6;
  const H = 0.8;
  for (let c = 0; c < courses; c++) {
    const off = c % 2 ? B / 2 : 0;
    for (let x = -width / 2 + B / 2 - off; x < width / 2; x += B) {
      const a = Math.max(x - B / 2, -width / 2);
      const b = Math.min(x + B / 2, width / 2);
      k.box(blocks, b - a - 0.02, H - 0.02, 0.8, (a + b) / 2, H / 2 + c * H, -depth / 2);
    }
    for (const sx of [-1, 1])
      for (let z = -depth / 2 + 0.4 + B / 2 - off; z < depth / 2; z += B) {
        const a = Math.max(z - B / 2, -depth / 2 + 0.4);
        const b = Math.min(z + B / 2, depth / 2);
        if (b - a < 0.2) continue;
        k.box(
          blocks,
          0.8,
          H - 0.02,
          b - a - 0.02,
          sx * (width / 2 - 0.4),
          H / 2 + c * H,
          (a + b) / 2,
        );
      }
  }
}
