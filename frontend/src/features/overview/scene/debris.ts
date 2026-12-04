/**
 * Debris that only exists once the structure fails: irregular rubble in several sizes,
 * bent reinforcement and glass shards. Each is a handful of hand-shaped variants shared by
 * many instances (rotation varies; shapes never look like repeated cubes).
 */

import * as THREE from "three";
import { ConvexGeometry } from "three/examples/jsm/geometries/ConvexGeometry.js";

import { rng, type Category, type Kind } from "./building";
import { metricUV, type Materials } from "./materials";

export interface DebrisMesh {
  geometry: THREE.BufferGeometry;
  material: THREE.Material;
  count: number;
  /** extents of the variant, for stacking */
  size: THREE.Vector3;
  kind: Kind;
  cat: Category;
  castShadow: boolean;
}

/** A broken lump: convex hull of jittered points on a squashed ellipsoid, faceted. */
function rubble(seed: number, sx: number, sy: number, sz: number): THREE.BufferGeometry {
  const r = rng(seed);
  const pts: THREE.Vector3[] = [];
  for (let i = 0; i < 16; i++) {
    const u = r() * 2 - 1;
    const a = r() * Math.PI * 2;
    const k = Math.sqrt(1 - u * u);
    const f = 0.7 + r() * 0.3;
    pts.push(new THREE.Vector3(Math.cos(a) * k * sx * f, u * sy * f, Math.sin(a) * k * sz * f));
  }
  // flat fracture faces: clip a couple of points onto planes
  pts.forEach((p) => {
    if (p.y > sy * 0.55) p.y = sy * 0.55;
    if (p.x < -sx * 0.6) p.x = -sx * 0.6;
  });
  const g = new ConvexGeometry(pts);
  g.computeBoundingBox();
  const c = g.boundingBox?.getCenter(new THREE.Vector3()) ?? new THREE.Vector3();
  g.translate(-c.x, -c.y, -c.z);
  return metricUV(g, 1.6);
}

/** A reinforcing bar bent by the collapse. */
function bentBar(seed: number, length: number): THREE.BufferGeometry {
  const r = rng(seed);
  const pts: THREE.Vector3[] = [];
  const n = 5;
  let dir = new THREE.Vector3(1, 0, 0);
  let p = new THREE.Vector3(-length / 2, 0, 0);
  for (let i = 0; i <= n; i++) {
    pts.push(p.clone());
    dir = dir
      .clone()
      .applyAxisAngle(new THREE.Vector3(0, 0, 1), (r() - 0.5) * 0.9)
      .applyAxisAngle(new THREE.Vector3(0, 1, 0), (r() - 0.5) * 0.7)
      .normalize();
    p = p.clone().addScaledVector(dir, length / n);
  }
  const g = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 24, 0.016, 5, false);
  g.computeBoundingBox();
  const c = g.boundingBox?.getCenter(new THREE.Vector3()) ?? new THREE.Vector3();
  g.translate(-c.x, -c.y, -c.z);
  return g;
}

/** A shard of a broken pane: an irregular thin triangle or quad. */
function shard(seed: number): THREE.BufferGeometry {
  const r = rng(seed);
  const s = new THREE.Shape();
  const k = r() < 0.5 ? 3 : 4;
  for (let i = 0; i < k; i++) {
    const a = (i / k) * Math.PI * 2 + r() * 0.8;
    const d = 0.25 + r() * 0.45;
    if (i === 0) s.moveTo(Math.cos(a) * d, Math.sin(a) * d);
    else s.lineTo(Math.cos(a) * d, Math.sin(a) * d);
  }
  s.closePath();
  const g = new THREE.ExtrudeGeometry(s, { depth: 0.012, bevelEnabled: false });
  g.rotateX(-Math.PI / 2);
  return g;
}

const sizeOf = (g: THREE.BufferGeometry) => {
  g.computeBoundingBox();
  return g.boundingBox?.getSize(new THREE.Vector3()) ?? new THREE.Vector3(1, 1, 1);
};

export function buildDebris(m: Materials, lite: boolean): DebrisMesh[] {
  const k = lite ? 0.35 : 1;
  const out: DebrisMesh[] = [];
  const add = (
    geometry: THREE.BufferGeometry,
    material: THREE.Material,
    count: number,
    kind: Kind,
    cat: Category,
    castShadow = true,
  ) =>
    out.push({
      geometry,
      material,
      count: Math.round(count * k),
      size: sizeOf(geometry),
      kind,
      cat,
      castShadow,
    });

  // concrete rubble: large blocks, medium lumps, small rubble
  [
    [1.6, 0.7, 1.2],
    [1.3, 0.8, 1.0],
  ].forEach(([x, y, z], i) =>
    add(rubble(11 + i, x ?? 1, y ?? 1, z ?? 1), m.concrete, 70, "rubble", 0),
  );
  [
    [0.7, 0.4, 0.55],
    [0.55, 0.45, 0.6],
    [0.65, 0.3, 0.45],
  ].forEach(([x, y, z], i) =>
    add(rubble(31 + i, x ?? 1, y ?? 1, z ?? 1), m.concrete, 210, "rubble", 0),
  );
  [
    [0.28, 0.18, 0.24],
    [0.22, 0.2, 0.3],
  ].forEach(([x, y, z], i) =>
    add(rubble(51 + i, x ?? 1, y ?? 1, z ?? 1), m.concrete, 420, "rubble", 0, false),
  );
  // bent reinforcement
  [2.4, 3.2, 1.8].forEach((len, i) => add(bentBar(71 + i, len), m.rebar, 70, "rebar", 1, false));
  // glass shards
  [0, 1, 2].forEach((i) => add(shard(91 + i), m.glass, 90, "shard", 3, false));
  // broken timber
  add(metricUV(new THREE.BoxGeometry(1.8, 0.05, 0.22), 2.4), m.timber, 80, "board", 2);
  return out;
}
