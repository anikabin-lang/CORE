/**
 * The city's planting: street trees along the pavements, lawns round some buildings, grass
 * verges on some street edges, and small parks in the open lots. A city, not a forest: trees
 * stop short of the crossings, skip places at random and thin out with distance.
 *
 * Trees are instanced (a trunk and two lumpy canopy shapes, tinted per tree), so thousands
 * cost a handful of draw calls; only those near the site cast shadows, since the sun's shadow
 * map covers the site alone. Lawns and verges are merged into one mesh: low slabs of turf
 * standing on the ground, never laid over one another, so no two surfaces share a height.
 */

import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

import { rng } from "./building";
import type { EnvMaterials } from "./envMaterials";
import { metricUV } from "./materials";

export interface Rect {
  x: number;
  z: number;
  w: number;
  d: number;
}

export interface CityPlan {
  roadsX: readonly number[];
  roadsZ: readonly number[];
  roadW: number;
  walk: number;
  /** city blocks with buildings (x0, x1, z0, z1) */
  blocks: { x0: number; x1: number; z0: number; z1: number }[];
  /** parcels left open */
  parks: Rect[];
  /** parcels with a building: the parcel and the building's footprint */
  lots: { parcel: Rect; building: Rect }[];
}

interface Tree {
  x: number;
  z: number;
  /** overall height, metres */
  h: number;
}

const GREENS = ["#4c6b33", "#577a37", "#44602e", "#62803f", "#3d5a2d", "#6a8746", "#50703a"];
/** The site block: no planting inside it. */
const inSite = (x: number, z: number) => Math.abs(x) < 91 && z > -71 && z < 106;

/** A lumpy canopy: an icosphere pushed in and out by a fixed noise. */
function canopy(seed: number, detail: number): THREE.BufferGeometry {
  const g = new THREE.IcosahedronGeometry(1, detail);
  const pos = g.getAttribute("position");
  const r = rng(seed);
  const lumps = Array.from({ length: 6 }, () =>
    new THREE.Vector3(r() - 0.5, r() * 0.8 - 0.2, r() - 0.5).normalize(),
  );
  const v = new THREE.Vector3();
  for (let i = 0; i < pos.count; i++) {
    v.fromBufferAttribute(pos, i);
    let k = 0.86;
    for (const l of lumps) k += Math.max(0, v.dot(l)) ** 3 * 0.18;
    v.multiplyScalar(k);
    v.y *= 0.9;
    pos.setXYZ(i, v.x, v.y, v.z);
  }
  g.computeVertexNormals();
  return g;
}

export function buildGreenery(env: EnvMaterials, plan: CityPlan, lite: boolean): THREE.Group {
  const group = new THREE.Group();
  const r = rng(707);
  const reach = lite ? 420 : 560;
  const near = 190; // trees this close to the site cast shadows
  const trees: Tree[] = [];
  const grass: THREE.BufferGeometry[] = [];
  const paths: THREE.BufferGeometry[] = [];
  /** a slab standing on the ground, its top at `top` */
  const slab = (x: number, z: number, w: number, d: number, top: number, yaw = 0) =>
    new THREE.BoxGeometry(w, top, d).rotateY(yaw).translate(x, top / 2, z);
  const TURF = 0.08; // lawns and verges
  const PATH = 0.12; // park paths stand a little proud of the lawn they cross
  const within = (x: number, z: number) => Math.hypot(x, z) < reach && !inSite(x, z);
  // fewer trees with distance: the far city reads as texture anyway
  const keep = (x: number, z: number) => r() < 1 - Math.min(0.55, Math.hypot(x, z) / reach / 1.6);

  // --- street trees: on the pavement, a little in from the kerb ----------------------------
  const kerb = plan.roadW / 2 + plan.walk * 0.55;
  const clear = plan.roadW / 2 + plan.walk + 6; // keep the crossings open
  const street = (along: "x" | "z", line: number) => {
    const others = along === "z" ? plan.roadsZ : plan.roadsX;
    for (const s of [-1, 1]) {
      // a few streets are left unplanted on one side
      if (r() < 0.2) continue;
      for (let t = -reach; t < reach; t += 10 + r() * 3) {
        if (others.some((o) => Math.abs(t - o) < clear)) continue;
        const x = along === "z" ? line + s * kerb : t;
        const z = along === "z" ? t : line + s * kerb;
        if (!within(x, z) || !keep(x, z) || r() < 0.18) continue;
        trees.push({ x: x + (r() - 0.5) * 0.4, z: z + (r() - 0.5) * 0.4, h: 7 + r() * 4.5 });
      }
    }
  };
  plan.roadsX.forEach((x) => street("z", x));
  plan.roadsZ.forEach((z) => street("x", z));

  // --- verges: grass in the setback between the pavement and the building line ------------
  // The south and north bands run the block's full width, setback included; the west and east
  // bands fit between them, so the four never overlap.
  const SET = 4; // the setback between pavement and block (city.ts)
  const band = SET - 0.3; // a strip of bare ground left along the pavement
  for (const b of plan.blocks) {
    const cx = (b.x0 + b.x1) / 2;
    const cz = (b.z0 + b.z1) / 2;
    if (!within(cx, cz)) continue;
    const w = b.x1 - b.x0 + SET * 2;
    const d = b.z1 - b.z0;
    if (r() < 0.28) grass.push(slab(cx, b.z0 - band / 2, w - 0.6, band, TURF));
    if (r() < 0.28) grass.push(slab(cx, b.z1 + band / 2, w - 0.6, band, TURF));
    if (r() < 0.28) grass.push(slab(b.x0 - band / 2, cz, band, d, TURF));
    if (r() < 0.28) grass.push(slab(b.x1 + band / 2, cz, band, d, TURF));
  }

  // --- lawns round some buildings, with a few trees in the setback ---------------------------
  for (const { parcel, building } of plan.lots) {
    if (!within(parcel.x, parcel.z) || r() > 0.26) continue;
    grass.push(slab(parcel.x, parcel.z, parcel.w - 2, parcel.d - 2, TURF));
    const mx = (parcel.w - building.w) / 2;
    const mz = (parcel.d - building.d) / 2;
    const n = Math.floor(r() * 4);
    for (let i = 0; i < n; i++) {
      const alongX = mz > mx;
      const margin = alongX ? mz : mx;
      if (margin < 3.5) continue;
      const side = r() < 0.5 ? -1 : 1;
      const x = alongX
        ? parcel.x + (r() - 0.5) * building.w
        : parcel.x + side * (building.w / 2 + margin / 2);
      const z = alongX
        ? parcel.z + side * (building.d / 2 + margin / 2)
        : parcel.z + (r() - 0.5) * building.d;
      trees.push({ x, z, h: Math.min(5.5 + r() * 4, 3 + margin * 1.4) });
    }
  }

  // --- pocket parks in the open lots: lawn, a crossing path, a loose group of trees ---------
  for (const p of plan.parks) {
    if (!within(p.x, p.z)) continue;
    grass.push(slab(p.x, p.z, p.w - 3, p.d - 3, TURF));
    // corner to corner, kept inside the lawn
    const diag = Math.hypot(p.w - 3, p.d - 3) - 4;
    paths.push(slab(p.x, p.z, 2.4, diag, PATH, Math.atan2(p.w, p.d)));
    const n = 5 + Math.floor(r() * 8);
    for (let i = 0; i < n; i++) {
      const x = p.x + (r() - 0.5) * (p.w - 8);
      const z = p.z + (r() - 0.5) * (p.d - 8);
      trees.push({ x, z, h: 6 + r() * 7 });
    }
  }

  // --- build ---------------------------------------------------------------------------------
  if (grass.length) {
    const g = metricUV(
      mergeGeometries(grass.map((q) => q.toNonIndexed())) ?? new THREE.BufferGeometry(),
      7,
    );
    grass.forEach((q) => q.dispose());
    const lawn = new THREE.Mesh(g, env.grass);
    lawn.receiveShadow = true;
    group.add(lawn);
  }
  if (paths.length) {
    const g = metricUV(
      mergeGeometries(paths.map((q) => q.toNonIndexed())) ?? new THREE.BufferGeometry(),
      3,
    );
    paths.forEach((q) => q.dispose());
    const walk = new THREE.Mesh(g, env.pavement);
    walk.receiveShadow = true;
    group.add(walk);
  }

  const trunk = new THREE.CylinderGeometry(0.11, 0.17, 1, 6).translate(0, 0.5, 0);
  // near the site the canopies are finer; beyond it a coarser shape reads the same
  const fine = [canopy(3, 2), canopy(9, 2)];
  const coarse = [canopy(3, 1), canopy(9, 1)];
  const m = new THREE.Matrix4();
  const q = new THREE.Quaternion();
  const up = new THREE.Vector3(0, 1, 0);
  const colour = new THREE.Color();
  for (const shadows of [true, false]) {
    if (lite && shadows) continue;
    const set = trees.filter((t) => (lite ? true : Math.hypot(t.x, t.z) < near === shadows));
    if (!set.length) continue;
    const trunks = new THREE.InstancedMesh(trunk, env.bark, set.length);
    const shapes = shadows ? fine : coarse;
    const crowns = shapes.map((g) => new THREE.InstancedMesh(g, env.foliage, set.length * 2));
    const used = [0, 0];
    set.forEach((t, i) => {
      const crown = t.h * (0.27 + r() * 0.06);
      const stem = t.h - crown * 1.7;
      m.compose(
        new THREE.Vector3(t.x, 0, t.z),
        q.identity(),
        new THREE.Vector3(1, stem + crown * 0.6, 1),
      );
      trunks.setMatrixAt(i, m);
      // a main crown and a smaller one beside it, so no two trees share a silhouette
      for (let c = 0; c < 2; c++) {
        const k = (i + c) % 2;
        const mesh = crowns[k];
        if (!mesh) continue;
        const s = c === 0 ? crown : crown * (0.55 + r() * 0.2);
        const a = r() * Math.PI * 2;
        const off = c === 0 ? 0 : crown * 0.55;
        q.setFromAxisAngle(up, r() * Math.PI * 2);
        m.compose(
          new THREE.Vector3(
            t.x + Math.cos(a) * off,
            stem + crown * (c === 0 ? 1 : 0.75),
            t.z + Math.sin(a) * off,
          ),
          q,
          new THREE.Vector3(
            s * (0.95 + r() * 0.15),
            s * (0.9 + r() * 0.2),
            s * (0.95 + r() * 0.15),
          ),
        );
        const n = used[k] ?? 0;
        mesh.setMatrixAt(n, m);
        colour
          .set(GREENS[Math.floor(r() * GREENS.length)] ?? "#4c6b33")
          .offsetHSL(0, 0, (r() - 0.5) * 0.06);
        mesh.setColorAt(n, colour);
        used[k] = n + 1;
      }
    });
    crowns.forEach((mesh, k) => {
      mesh.count = used[k] ?? 0;
    });
    for (const mesh of [trunks, ...crowns]) {
      mesh.castShadow = shadows;
      mesh.receiveShadow = shadows;
      mesh.computeBoundingSphere();
      group.add(mesh);
    }
  }
  return group;
}
