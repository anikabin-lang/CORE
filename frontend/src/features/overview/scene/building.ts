/**
 * The tower, as the pieces it will be taken down into. Metres throughout. Every piece is
 * real geometry (no scaled cubes): Voronoi-fractured slabs, I-section steel, a concrete
 * core, a glazed curtain wall with frames, formwork, props, rebar and scaffolding.
 * Pieces of one shape share an InstancedMesh; each instance has a home pose and metadata
 * that the choreography uses (storey, kind, category, size).
 */

import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

import { metricUV, type Materials } from "./materials";

export type Category = 0 | 1 | 2 | 3; // concrete, steel, timber, other
export type Kind =
  | "slab"
  | "core"
  | "column"
  | "beam"
  | "glass"
  | "frame"
  | "formwork"
  | "prop"
  | "rebar"
  | "tube"
  | "board"
  | "rubble"
  | "shard";

export interface PieceSpec {
  mesh: number;
  pos: THREE.Vector3;
  quat: THREE.Quaternion;
  storey: number;
  kind: Kind;
  cat: Category;
  /** extents of the piece in its own frame (for stacking) */
  size: THREE.Vector3;
  /** for slab shards: direction the crack opens toward */
  crack?: THREE.Vector3;
}

export interface BuildingMesh {
  geometry: THREE.BufferGeometry;
  material: THREE.Material;
  count: number;
  castShadow: boolean;
}

export interface Building {
  meshes: BuildingMesh[];
  pieces: PieceSpec[];
  storeys: number;
  height: number;
}

export const W = 21; // x: seven 3 m facade modules
export const D = 15; // z: five 3 m facade modules
export const STOREY = 3.4;
export const SLAB = 0.3;
export const PODIUM = 0.6;

export function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** An I-section (flange width b, depth h) extruded along +z for `length`, centred. */
export function iSection(b: number, h: number, tf: number, tw: number, length: number) {
  const s = new THREE.Shape();
  s.moveTo(-b / 2, -h / 2);
  s.lineTo(b / 2, -h / 2);
  s.lineTo(b / 2, -h / 2 + tf);
  s.lineTo(tw / 2, -h / 2 + tf);
  s.lineTo(tw / 2, h / 2 - tf);
  s.lineTo(b / 2, h / 2 - tf);
  s.lineTo(b / 2, h / 2);
  s.lineTo(-b / 2, h / 2);
  s.lineTo(-b / 2, h / 2 - tf);
  s.lineTo(-tw / 2, h / 2 - tf);
  s.lineTo(-tw / 2, -h / 2 + tf);
  s.lineTo(-b / 2, -h / 2 + tf);
  s.closePath();
  const g = new THREE.ExtrudeGeometry(s, { depth: length, bevelEnabled: false });
  g.translate(0, 0, -length / 2);
  return g;
}

function box(w: number, h: number, d: number, bevel = 0.015) {
  if (bevel <= 0) return new THREE.BoxGeometry(w, h, d);
  const s = new THREE.Shape();
  s.moveTo(-w / 2 + bevel, -d / 2 + bevel);
  s.lineTo(w / 2 - bevel, -d / 2 + bevel);
  s.lineTo(w / 2 - bevel, d / 2 - bevel);
  s.lineTo(-w / 2 + bevel, d / 2 - bevel);
  s.closePath();
  const g = new THREE.ExtrudeGeometry(s, {
    depth: h - bevel * 2,
    bevelEnabled: true,
    bevelThickness: bevel,
    bevelSize: bevel,
    bevelSegments: 1,
  });
  g.rotateX(-Math.PI / 2);
  g.translate(0, -(h - bevel * 2) / 2, 0);
  return g;
}

type Poly = [number, number][];

/** Clip a convex polygon by the half-plane closer to `a` than to `b`. */
function clip(poly: Poly, a: [number, number], b: [number, number]): Poly {
  const mx = (a[0] + b[0]) / 2;
  const my = (a[1] + b[1]) / 2;
  const nx = b[0] - a[0];
  const ny = b[1] - a[1];
  const side = (p: [number, number]) => (p[0] - mx) * nx + (p[1] - my) * ny;
  const out: Poly = [];
  for (let i = 0; i < poly.length; i++) {
    const p = poly[i] as [number, number];
    const q = poly[(i + 1) % poly.length] as [number, number];
    const sp = side(p);
    const sq = side(q);
    if (sp <= 0) out.push(p);
    if ((sp < 0 && sq > 0) || (sp > 0 && sq < 0)) {
      const t = sp / (sp - sq);
      out.push([p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t]);
    }
  }
  return out;
}

/** A W × D slab cut into Voronoi shards (polygons in slab-local x/z). */
function fracture(seed: number, cells: number): Poly[] {
  const r = rng(seed);
  const sites: [number, number][] = [];
  const cols = Math.ceil(Math.sqrt(cells * (W / D)));
  const rows = Math.ceil(cells / cols);
  for (let j = 0; j < rows; j++)
    for (let i = 0; i < cols; i++) {
      sites.push([
        -W / 2 + ((i + 0.2 + r() * 0.6) / cols) * W,
        -D / 2 + ((j + 0.2 + r() * 0.6) / rows) * D,
      ]);
    }
  return sites.map((s) => {
    let poly: Poly = [
      [-W / 2, -D / 2],
      [W / 2, -D / 2],
      [W / 2, D / 2],
      [-W / 2, D / 2],
    ];
    for (const o of sites) if (o !== s) poly = clip(poly, s, o);
    return poly;
  });
}

function shardGeometry(poly: Poly): { geo: THREE.BufferGeometry; centre: THREE.Vector2 } {
  const c = new THREE.Vector2();
  poly.forEach(([x, y]) => c.add(new THREE.Vector2(x, y)));
  c.divideScalar(poly.length);
  // a hair of inset so neighbouring shards read as separate castings
  const shape = new THREE.Shape(
    poly.map(([x, y]) => new THREE.Vector2(x - c.x, y - c.y).multiplyScalar(0.996)),
  );
  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: SLAB - 0.04,
    bevelEnabled: true,
    bevelThickness: 0.02,
    bevelSize: 0.03,
    bevelSegments: 1,
  });
  geo.rotateX(Math.PI / 2); // shape x/y → world x/z, thickness along −y
  geo.translate(0, (SLAB - 0.04) / 2, 0);
  return { geo, centre: c };
}

export function buildTower(m: Materials, lite: boolean): Building {
  const storeys = lite ? 11 : 16;
  const glazedTo = storeys - 3; // the top three storeys are still frame and formwork
  const meshes: BuildingMesh[] = [];
  const pieces: PieceSpec[] = [];
  const add = (geometry: THREE.BufferGeometry, material: THREE.Material, castShadow = true) => {
    meshes.push({ geometry, material, count: 0, castShadow });
    return meshes.length - 1;
  };
  const place = (mesh: number, spec: Omit<PieceSpec, "mesh">) => {
    const target = meshes[mesh];
    if (target) target.count++;
    pieces.push({ mesh, ...spec });
  };
  const q0 = new THREE.Quaternion();
  const qy90 = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), Math.PI / 2);
  const qx90 = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), Math.PI / 2);

  const slabTop = (s: number) => PODIUM + s * STOREY; // top surface of the slab at level s
  const storeyMid = (s: number) => slabTop(s) + (STOREY - SLAB) / 2;

  // --- slabs: 4 fracture patterns, each shard its own instanced geometry ---------------
  const patterns = Array.from({ length: lite ? 2 : 4 }, (_, i) =>
    fracture(101 + i * 17, lite ? 7 : 11).map((poly) => {
      const { geo, centre } = shardGeometry(poly);
      const mesh = add(metricUV(geo, 2.4), m.concrete);
      const bb = new THREE.Box3().setFromBufferAttribute(
        geo.getAttribute("position") as THREE.BufferAttribute,
      );
      return { mesh, centre, size: bb.getSize(new THREE.Vector3()) };
    }),
  );
  for (let s = 1; s <= storeys; s++) {
    const shards = patterns[s % patterns.length] ?? [];
    for (const sh of shards) {
      place(sh.mesh, {
        pos: new THREE.Vector3(sh.centre.x, slabTop(s) - SLAB / 2, sh.centre.y),
        quat: q0.clone(),
        storey: s,
        kind: "slab",
        cat: 0,
        size: sh.size,
        crack: new THREE.Vector3(sh.centre.x, 0, sh.centre.y).normalize(),
      });
    }
  }

  // --- structure ---------------------------------------------------------------------------
  const colH = STOREY - SLAB;
  const colGeo = metricUV(iSection(0.36, 0.36, 0.035, 0.022, colH), 1.2);
  colGeo.applyQuaternion(qx90.clone().invert());
  const column = add(colGeo, m.steel);
  const colXs = [-10.1, -3.4, 3.4, 10.1];
  const colZs = [-7.1, 0, 7.1];
  const beamGeo = metricUV(iSection(0.22, 0.46, 0.026, 0.017, 6.5), 1.2);
  const beam = add(beamGeo, m.steel);
  const coreLong = add(metricUV(box(6, colH, 0.3), 2.4), m.concrete);
  const coreShort = add(metricUV(box(0.3, colH, 4.4), 2.4), m.concrete);

  for (let s = 0; s < storeys; s++) {
    const y = storeyMid(s);
    const st = s + 1; // the storey's pieces leave with the slab above them
    for (const x of colXs)
      for (const z of colZs)
        place(column, {
          pos: new THREE.Vector3(x, y, z),
          quat: q0.clone(),
          storey: st,
          kind: "column",
          cat: 1,
          size: new THREE.Vector3(0.36, colH, 0.36),
        });
    const by = slabTop(s + 1) - SLAB - 0.21;
    for (const z of [-7.1, 7.1])
      for (const x of [-6.75, 0, 6.75])
        place(beam, {
          pos: new THREE.Vector3(x, by, z),
          quat: qy90.clone(),
          storey: st,
          kind: "beam",
          cat: 1,
          size: new THREE.Vector3(0.22, 0.46, 6.5), // local frame: length along z
        });
    for (const x of [-10.1, 10.1])
      for (const z of [-3.55, 3.55])
        place(beam, {
          pos: new THREE.Vector3(x, by, z),
          quat: q0.clone(),
          storey: st,
          kind: "beam",
          cat: 1,
          size: new THREE.Vector3(0.22, 0.46, 6.5), // local frame: length along z
        });
    for (const z of [-2.35, 2.35])
      place(coreLong, {
        pos: new THREE.Vector3(0, y, z),
        quat: q0.clone(),
        storey: st,
        kind: "core",
        cat: 0,
        size: new THREE.Vector3(6, colH, 0.3),
      });
    for (const x of [-3.15, 3.15])
      place(coreShort, {
        pos: new THREE.Vector3(x, y, 0),
        quat: q0.clone(),
        storey: st,
        kind: "core",
        cat: 0,
        size: new THREE.Vector3(0.3, colH, 4.4),
      });
  }

  // --- curtain wall: 3 m modules, pane + aluminium frame with a centre mullion ----------
  const paneH = STOREY - 0.5;
  const pane = add(box(2.94, paneH, 0.028, 0), m.glass, false);
  const frameParts = [
    new THREE.BoxGeometry(0.07, STOREY - 0.36, 0.16).translate(-1.47, 0, 0),
    new THREE.BoxGeometry(0.07, STOREY - 0.36, 0.16).translate(1.47, 0, 0),
    new THREE.BoxGeometry(0.05, STOREY - 0.36, 0.12).translate(0, 0, 0.02),
    new THREE.BoxGeometry(3, 0.09, 0.16).translate(0, (STOREY - 0.36) / 2, 0),
    new THREE.BoxGeometry(3, 0.09, 0.16).translate(0, -(STOREY - 0.36) / 2, 0),
    new THREE.BoxGeometry(3, 0.05, 0.1).translate(0, -0.55, 0.03),
  ];
  const frameGeo = mergeGeometries(frameParts) ?? new THREE.BoxGeometry(3, STOREY, 0.1);
  frameParts.forEach((g) => g.dispose());
  const frame = add(frameGeo, m.frame);
  const facade = (s: number, along: "x" | "z", offset: number) => {
    const n = along === "x" ? 7 : 5;
    for (let i = 0; i < n; i++) {
      // the upper glazed storeys are still being closed in: some modules not yet hung
      if (s >= glazedTo - 2 && (i + s + (along === "x" ? 0 : 1)) % 3 === 0) continue;
      const u = -((n - 1) * 3) / 2 + i * 3;
      const pos =
        along === "x"
          ? new THREE.Vector3(u, storeyMid(s) - 0.12, offset)
          : new THREE.Vector3(offset, storeyMid(s) - 0.12, u);
      const quat = along === "x" ? q0.clone() : qy90.clone();
      place(pane, {
        pos,
        quat,
        storey: s + 1,
        kind: "glass",
        cat: 3,
        size: new THREE.Vector3(2.94, paneH, 0.03),
      });
      place(frame, {
        pos: pos.clone(),
        quat: quat.clone(),
        storey: s + 1,
        kind: "frame",
        cat: 3,
        size: new THREE.Vector3(3, STOREY - 0.36, 0.16),
      });
    }
  };
  for (let s = 0; s < glazedTo; s++) {
    facade(s, "x", D / 2 + 0.22);
    facade(s, "x", -D / 2 - 0.22);
    facade(s, "z", -W / 2 - 0.22);
    if (s >= (lite ? 3 : 5)) facade(s, "z", W / 2 + 0.22); // the east face is scaffolded below
  }

  // --- the top storeys: formwork, props, rebar starters ----------------------------------
  const formwork = add(metricUV(box(2.4, 0.9, 0.02, 0), 2.4), m.timber);
  const prop = add(metricUV(box(0.1, colH, 0.1, 0), 1.2), m.timber);
  const rebarGeo = new THREE.CylinderGeometry(0.016, 0.016, 1.4, 6);
  const rebar = add(rebarGeo, m.rebar, false);
  for (let s = glazedTo; s < storeys; s++) {
    const y = slabTop(s + 1) + 0.45;
    for (let i = 0; i < 8; i++)
      for (const z of [-D / 2 - 0.05, D / 2 + 0.05])
        place(formwork, {
          pos: new THREE.Vector3(-W / 2 + 1.3 + i * 2.6, y, z),
          quat: q0.clone(),
          storey: s + 1,
          kind: "formwork",
          cat: 2,
          size: new THREE.Vector3(2.4, 0.9, 0.02),
        });
    for (let i = 0; i < 6; i++)
      for (const x of [-W / 2 - 0.05, W / 2 + 0.05])
        place(formwork, {
          pos: new THREE.Vector3(x, y, -D / 2 + 1.2 + i * 2.5),
          quat: qy90.clone(),
          storey: s + 1,
          kind: "formwork",
          cat: 2,
          size: new THREE.Vector3(2.4, 0.9, 0.02),
        });
    for (const x of [-6, -1.5, 1.5, 6])
      for (const z of [-3, 3])
        place(prop, {
          pos: new THREE.Vector3(x, storeyMid(s), z),
          quat: q0.clone(),
          storey: s + 1,
          kind: "prop",
          cat: 2,
          size: new THREE.Vector3(0.1, colH, 0.1),
        });
  }
  const top = slabTop(storeys);
  for (const x of colXs)
    for (const z of colZs)
      for (const [dx, dz] of [
        [-0.12, -0.12],
        [0.12, 0.12],
      ] as const)
        place(rebar, {
          pos: new THREE.Vector3(x + dx, top + 0.7, z + dz),
          quat: q0.clone(),
          storey: storeys,
          kind: "rebar",
          cat: 1,
          size: new THREE.Vector3(0.032, 1.4, 0.032),
        });

  // --- scaffold on the east face, lower storeys ------------------------------------------
  const scaffTop = lite ? 3 : 5;
  const tubeV = add(new THREE.CylinderGeometry(0.024, 0.024, STOREY, 8), m.steel);
  const tubeH = add(new THREE.CylinderGeometry(0.024, 0.024, 4, 8).rotateZ(Math.PI / 2), m.steel);
  const board = add(metricUV(box(4, 0.04, 0.24, 0), 2.4), m.timber);
  for (let s = 0; s < scaffTop; s++) {
    const st = s + 1;
    for (let i = 0; i < 5; i++) {
      const z = -8 + i * 4;
      for (const x of [W / 2 + 0.7, W / 2 + 1.7])
        place(tubeV, {
          pos: new THREE.Vector3(x, PODIUM + s * STOREY + STOREY / 2, z),
          quat: q0.clone(),
          storey: st,
          kind: "tube",
          cat: 1,
          size: new THREE.Vector3(0.05, STOREY, 0.05),
        });
    }
    for (let i = 0; i < 4; i++) {
      const z = -6 + i * 4;
      for (const x of [W / 2 + 0.7, W / 2 + 1.7])
        place(tubeH, {
          pos: new THREE.Vector3(x, PODIUM + (s + 1) * STOREY - 0.1, z),
          quat: qy90.clone(),
          storey: st,
          kind: "tube",
          cat: 1,
          size: new THREE.Vector3(4, 0.05, 0.05),
        });
      for (let k = 0; k < 3; k++)
        place(board, {
          pos: new THREE.Vector3(W / 2 + 0.85 + k * 0.3, PODIUM + (s + 1) * STOREY - 0.05, z),
          quat: qy90.clone(),
          storey: st,
          kind: "board",
          cat: 2,
          size: new THREE.Vector3(4, 0.04, 0.24),
        });
    }
  }

  return { meshes, pieces, storeys, height: slabTop(storeys) };
}
