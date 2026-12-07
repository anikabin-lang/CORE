/**
 * The city around the site: a road grid with markings and raised pavements, and blocks of
 * buildings with textured facades, parapets and rooftop plant, rising toward a downtown
 * cluster on the north-west horizon. Merged by material; no shadows beyond the site.
 *
 * The ground plan tiles the plane once, all at y = 0 with nothing laid over anything else:
 * road segments between junctions, the junction squares, a kerbed pavement ring round each
 * block, the ground inside it, and the open land beyond the grid. The site's block is left to
 * the site. Lane markings are painted by the road material from a per-vertex lane coordinate
 * rather than laid on top as strips. (Overlapping, nearly coplanar surfaces were what made
 * the roads, junctions and kerbs flicker.)
 * The planting (greenery.ts) follows the same plan: street trees, lawns, verges and parks.
 */

import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

import { rng } from "./building";
import type { EnvMaterials } from "./envMaterials";
import { buildGreenery, type CityPlan } from "./greenery";
import { metricUV } from "./materials";
import { SITE } from "./site";

/** Road centre lines. The site block sits between x = ±95 and z = −75 / 110. */
const ROADS_X = [-695, -575, -455, -335, -215, -95, 95, 215, 335, 455, 575, 695];
const ROADS_Z = [-675, -555, -435, -315, -195, -75, 110, 230, 350, 470, 590, 710];
const ROAD_W = 14;
const WALK = 4;
const EXTENT = 720;

function plane(w: number, d: number, x: number, y: number, z: number) {
  return new THREE.PlaneGeometry(w, d).rotateX(-Math.PI / 2).translate(x, y, z);
}

export function buildCity(m: EnvMaterials, lotGround: THREE.Material, lite: boolean): THREE.Group {
  const group = new THREE.Group();
  const r = rng(404);
  const roads: THREE.BufferGeometry[] = [];
  const ground: THREE.BufferGeometry[] = [];
  const walks: THREE.BufferGeometry[] = [];
  const facades: THREE.BufferGeometry[][] = m.facades.map(() => []);
  const roofs: THREE.BufferGeometry[] = [];
  // the plan, for the planting (recorded only: it draws nothing from the layout's sequence)
  const plan: CityPlan = {
    roadsX: ROADS_X,
    roadsZ: ROADS_Z,
    roadW: ROAD_W,
    walk: WALK,
    blocks: [],
    parks: [],
    lots: [],
  };

  // --- the ground plan ----------------------------------------------------------------------
  const HALF = ROAD_W / 2;
  /** The intervals between roads along one axis, out to the edge of the grid. */
  const gaps = (lines: readonly number[]) => {
    const out: [number, number][] = [];
    let from = -EXTENT;
    for (const c of lines) {
      out.push([from, c - HALF]);
      from = c + HALF;
    }
    out.push([from, EXTENT]);
    return out;
  };
  const gx = gaps(ROADS_X);
  const gz = gaps(ROADS_Z);
  const rect = (x0: number, x1: number, z0: number, z1: number) =>
    plane(x1 - x0, z1 - z0, (x0 + x1) / 2, 0, (z0 + z1) / 2);

  // Road surfaces: a segment of each road between junctions, then the junction squares.
  // aLane = (offset from the centre line, distance along it, 1 where lines are painted).
  const road = (x0: number, x1: number, z0: number, z1: number, along: "x" | "z" | null) => {
    const g = rect(x0, x1, z0, z1);
    const pos = g.getAttribute("position");
    const lane = new Float32Array(pos.count * 3);
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i);
      const z = pos.getZ(i);
      lane[i * 3] = along === "z" ? x - (x0 + x1) / 2 : z - (z0 + z1) / 2;
      lane[i * 3 + 1] = along === "z" ? z : x;
      lane[i * 3 + 2] = along ? 1 : 0;
    }
    g.setAttribute("aLane", new THREE.BufferAttribute(lane, 3));
    roads.push(g);
  };
  for (const x of ROADS_X) for (const [z0, z1] of gz) road(x - HALF, x + HALF, z0, z1, "z");
  for (const z of ROADS_Z) for (const [x0, x1] of gx) road(x0, x1, z - HALF, z + HALF, "x");
  for (const x of ROADS_X)
    for (const z of ROADS_Z) road(x - HALF, x + HALF, z - HALF, z + HALF, null);

  // Each block: a kerbed pavement ring along its road sides (two full-length bands, the side
  // bands between them, so no two pieces share a face), and the ground inside it.
  const KERB = 0.15;
  const slab = (x0: number, x1: number, z0: number, z1: number) =>
    walks.push(
      new THREE.BoxGeometry(x1 - x0, KERB, z1 - z0).translate(
        (x0 + x1) / 2,
        KERB / 2,
        (z0 + z1) / 2,
      ),
    );
  for (const [x0, x1] of gx)
    for (const [z0, z1] of gz) {
      // the site lays its own ground, fenced at the kerb
      if (x0 === SITE.x0 && x1 === SITE.x1 && z0 === SITE.z0 && z1 === SITE.z1) continue;
      const w = x0 > -EXTENT ? WALK : 0;
      const e = x1 < EXTENT ? WALK : 0;
      const s = z0 > -EXTENT ? WALK : 0;
      const n = z1 < EXTENT ? WALK : 0;
      if (s) slab(x0, x1, z0, z0 + s);
      if (n) slab(x0, x1, z1 - n, z1);
      if (w) slab(x0, x0 + w, z0 + s, z1 - n);
      if (e) slab(x1 - e, x1, z0 + s, z1 - n);
      ground.push(rect(x0 + w, x1 - e, z0 + s, z1 - n));
    }
  // the open land beyond the grid, out past the far plane (2600 m) from every camera position
  const FAR = EXTENT * 4.5;
  ground.push(
    rect(-FAR, -EXTENT, -FAR, FAR),
    rect(EXTENT, FAR, -FAR, FAR),
    rect(-EXTENT, EXTENT, -FAR, -EXTENT),
    rect(-EXTENT, EXTENT, EXTENT, FAR),
  );

  // buildings, block by block
  const downtown = new THREE.Vector2(-470, -420);
  for (let i = 0; i < ROADS_X.length - 1; i++)
    for (let j = 0; j < ROADS_Z.length - 1; j++) {
      const x0 = (ROADS_X[i] ?? 0) + ROAD_W / 2 + WALK + 4;
      const x1 = (ROADS_X[i + 1] ?? 0) - ROAD_W / 2 - WALK - 4;
      const z0 = (ROADS_Z[j] ?? 0) + ROAD_W / 2 + WALK + 4;
      const z1 = (ROADS_Z[j + 1] ?? 0) - ROAD_W / 2 - WALK - 4;
      const cx = (x0 + x1) / 2;
      const cz = (z0 + z1) / 2;
      if (Math.abs(cx) < 95 && cz > -75 && cz < 110) continue; // the construction site
      // every block, on phones too: the clear top view shows the city out to its edges
      const toDowntown = new THREE.Vector2(cx, cz).distanceTo(downtown);
      const tall = Math.max(0, 1 - toDowntown / 380);
      plan.blocks.push({ x0, x1, z0, z1 });
      // lots: split the block into 2 × 2 or 3 × 2 parcels
      const nx = r() < 0.5 ? 2 : 3;
      const nz = 2;
      for (let a = 0; a < nx; a++)
        for (let b = 0; b < nz; b++) {
          const open = r() < 0.12; // a gap: car park or open lot
          const pw = (x1 - x0) / nx;
          const pd = (z1 - z0) / nz;
          if (open) {
            plan.parks.push({ x: x0 + pw * (a + 0.5), z: z0 + pd * (b + 0.5), w: pw, d: pd });
            continue;
          }
          const w = pw * (0.62 + r() * 0.3);
          const d = pd * (0.62 + r() * 0.3);
          const x = x0 + pw * (a + 0.5);
          const z = z0 + pd * (b + 0.5);
          const near = Math.hypot(x, z) < 260;
          const h = Math.round((near ? 10 + r() * 22 : 12 + r() * 30) + tall * (40 + r() * 110));
          const f = Math.floor(r() * facades.length);
          const list = facades[f] ?? facades[0];
          plan.lots.push({ parcel: { x, z, w: pw, d: pd }, building: { x, z, w, d } });
          // four walls as vertical planes
          const walls = [
            new THREE.PlaneGeometry(w, h).translate(x, h / 2, z + d / 2),
            new THREE.PlaneGeometry(w, h).rotateY(Math.PI).translate(x, h / 2, z - d / 2),
            new THREE.PlaneGeometry(d, h).rotateY(Math.PI / 2).translate(x + w / 2, h / 2, z),
            new THREE.PlaneGeometry(d, h).rotateY(-Math.PI / 2).translate(x - w / 2, h / 2, z),
          ];
          list?.push(...walls);
          roofs.push(plane(w, d, x, h, z));
          roofs.push(new THREE.BoxGeometry(w, 1.1, 0.3).translate(x, h + 0.55, z + d / 2 - 0.15));
          roofs.push(new THREE.BoxGeometry(w, 1.1, 0.3).translate(x, h + 0.55, z - d / 2 + 0.15));
          roofs.push(new THREE.BoxGeometry(0.3, 1.1, d).translate(x + w / 2 - 0.15, h + 0.55, z));
          roofs.push(new THREE.BoxGeometry(0.3, 1.1, d).translate(x - w / 2 + 0.15, h + 0.55, z));
          const plant = 1 + Math.floor(r() * 3);
          for (let k = 0; k < plant; k++)
            roofs.push(
              new THREE.BoxGeometry(2 + r() * 5, 1.5 + r() * 2.5, 2 + r() * 4).translate(
                x + (r() - 0.5) * w * 0.5,
                h + 1.4,
                z + (r() - 0.5) * d * 0.5,
              ),
            );
        }
    }

  const merge = (list: THREE.BufferGeometry[], tile: number) => {
    const g =
      mergeGeometries(list.map((p) => (p.index ? p.toNonIndexed() : p))) ??
      new THREE.BufferGeometry();
    list.forEach((p) => p.dispose());
    return tile > 0 ? metricUV(g, tile) : g;
  };
  const add = (g: THREE.BufferGeometry, mat: THREE.Material, receive = true) => {
    const mesh = new THREE.Mesh(g, mat);
    mesh.receiveShadow = receive;
    group.add(mesh);
  };
  add(merge(ground, 4), lotGround);
  add(merge(roads, 9), m.roadway);
  add(merge(walks, 3), m.pavement);
  facades.forEach((list, i) => {
    if (list.length) add(merge(list, 13.6), m.facades[i] ?? m.roof, false);
  });
  add(merge(roofs, 0), m.roof, false);
  group.add(buildGreenery(m, plan, lite));
  return group;
}
