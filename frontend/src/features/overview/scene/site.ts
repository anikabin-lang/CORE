/**
 * The construction site, laid out like a real one (metres; the tower stands at the origin):
 *   south frontage (z ≈ 103): hoarding, the gate, signage; site offices behind it
 *   west: container storage, a materials compound (rebar, timber, plywood, pallets, pipes),
 *         exposed foundations for the next phase
 *   around the tower: haul roads with tyre tracks, barriers, an excavator, trucks, a mixer,
 *         a concrete pump, a tower crane and a mobile crane
 *   east (x ≈ 34–74): the recovery yard, whose bays and racks rise when sorting starts
 *   south-east: aggregate bays (crushed concrete, sand, topsoil); north-east: stockpiles
 *   the fenced boundaries carry green debris netting, and so does the scaffold round the
 *   tower's unfinished top storeys, until the strip-out begins
 *   two vehicles work behind the tower, clear of every camera position: a mixer driving to
 *   the concrete pump, a tipper carting toward the stockpiles. They move with scroll, so they
 *   rest when the page does.
 */

import * as THREE from "three";

import { smoothstep } from "../choreography";

import { D as TOWER_D, PODIUM, STOREY, W as TOWER_W } from "./building";
import type { EnvMaterials } from "./envMaterials";
import { metricUV, type Materials } from "./materials";
import {
  Kit,
  MIXER_DRUM,
  bagPallet,
  bay,
  blockPallet,
  formwork,
  mixerDrum,
  mound,
  netting,
  palletStack,
  cabins,
  container,
  dumpTruck,
  excavator,
  fence,
  foundations,
  hoarding,
  jerseyBarriers,
  mixerTruck,
  mobileCrane,
  pipes,
  plywoodStack,
  pumpTruck,
  rebarBundle,
  timberStack,
  towerCrane,
  type PlantMats,
} from "./props";

export const SITE = { x0: -88, x1: 88, z0: -68, z1: 103 };

export interface Site {
  group: THREE.Group;
  /** the recovery yard's bays and racks: they rise when sorting starts */
  yard: THREE.Group;
  /** the translucent light sheet of the scanner */
  sheet: THREE.Mesh;
  /** site life that follows scroll progress: the working vehicles, the scaffold netting */
  update(p: number): void;
  dispose(): void;
}

/**
 * The site's ground, in layers that never share a height and, within a layer, never overlap:
 * gravel over the whole block; slabs of concrete hardstanding and asphalt road standing on it;
 * then the paint (mud, compacted soil, tyre tracks), each piece just above the highest surface
 * under it, and drawn in a fixed order rather than sorted, so where two cross they cannot swap
 * from one frame to the next.
 */
type Area = readonly [x0: number, x1: number, z0: number, z1: number];
/** hardstanding round the tower, and the recovery yard (up to the east road) */
const CONCRETE: { top: number; areas: Area[] } = {
  top: 0.03,
  areas: [
    [-30, 30, -26, 30],
    [32, 76, -20, 38],
  ],
};
/** the roads, butt-jointed: the haul road from the gate, the east road from its side, and the
 * road to the compound and offices from its other side */
const ASPHALT: { top: number; areas: Area[] } = {
  top: 0.055,
  areas: [
    [-15, -5, 30, 103],
    [-5, 76, 38, 46],
    [-78, -15, 66, 74],
  ],
};
/** paint lies this far over the surface beneath it */
const PAINT = 0.02;

/** The height of the site's ground at (x, z). */
export function surfaceAt(x: number, z: number): number {
  for (const layer of [ASPHALT, CONCRETE])
    if (layer.areas.some(([x0, x1, z0, z1]) => x >= x0 && x <= x1 && z >= z0 && z <= z1))
      return layer.top;
  return 0;
}

/** The highest ground under a w × d rectangle centred at (x, z), its long axis turned by `yaw`. */
function highestUnder(x: number, z: number, w: number, d: number, yaw: number): number {
  let top = 0;
  const c = Math.cos(yaw);
  const s = Math.sin(yaw);
  for (let i = 0; i <= 8; i++)
    for (let j = 0; j <= 8; j++) {
      const u = (i / 8 - 0.5) * w;
      const v = (j / 8 - 0.5) * d;
      top = Math.max(top, surfaceAt(x + u * c + v * s, z - u * s + v * c));
    }
  return top;
}

/** A slab of ground surface standing on the gravel, its top at `top`. */
function ground(material: THREE.Material, [x0, x1, z0, z1]: Area, top: number, tile: number) {
  const g =
    top > 0
      ? new THREE.BoxGeometry(x1 - x0, top, z1 - z0).translate(0, top / 2, 0)
      : new THREE.PlaneGeometry(x1 - x0, z1 - z0).rotateX(-Math.PI / 2);
  g.translate((x0 + x1) / 2, 0, (z0 + z1) / 2);
  const mesh = new THREE.Mesh(metricUV(g, tile), material);
  mesh.receiveShadow = true;
  return mesh;
}

/** A strip of tyre tracks from a to b (on the ground). */
function tracks(
  material: THREE.Material,
  ax: number,
  az: number,
  bx: number,
  bz: number,
  width = 3,
) {
  const len = Math.hypot(bx - ax, bz - az);
  const g = new THREE.PlaneGeometry(width, len).rotateX(-Math.PI / 2);
  const uv = g.getAttribute("uv");
  for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i), (uv.getY(i) * len) / 12);
  const yaw = Math.atan2(bx - ax, bz - az);
  const x = (ax + bx) / 2;
  const z = (az + bz) / 2;
  g.rotateY(yaw);
  g.translate(x, highestUnder(x, z, width, len, yaw) + PAINT, z);
  const mesh = new THREE.Mesh(g, material);
  mesh.receiveShadow = true;
  return mesh;
}

/** A ground decal (mud, compacted soil) of w × d, turned by `yaw`. */
function patch(material: THREE.Material, x: number, z: number, w: number, d: number, yaw: number) {
  const g = new THREE.PlaneGeometry(w, d)
    .rotateX(-Math.PI / 2)
    .rotateY(yaw)
    .translate(x, highestUnder(x, z, w, d, yaw) + PAINT, z);
  const mesh = new THREE.Mesh(g, material);
  mesh.receiveShadow = true;
  return mesh;
}

/** Out and back along a route, easing to rest at each end: 0 → 1 → 0 per unit of `t`. */
export function shuttle(t: number): number {
  const f = t - Math.floor(t);
  const u = f < 0.5 ? f * 2 : 2 - f * 2;
  return u * u * (3 - 2 * u);
}

/**
 * The mixer's route, behind the tower from every camera: north along x = −48 from the
 * material stacks to the concrete pump, stopping a few metres short of it.
 */
export const MIXER_ROUTE = { x: -48, from: 12, to: -22, cycles: 5 };
/**
 * The tipper's route, also behind the tower: z = −28, from the dig toward the stockpiles in
 * the north-east, between the mobile crane and the recovery yard's back wall.
 */
export const TIPPER_ROUTE = { z: -28, from: 16, to: 50, cycles: 4, phase: 0.35 };

export function buildSite(m: Materials, env: EnvMaterials, lite: boolean, storeys: number): Site {
  const group = new THREE.Group();
  const shadows = !lite;

  // --- ground surfaces ---------------------------------------------------------------------
  group.add(ground(env.gravel, [SITE.x0, SITE.x1, SITE.z0, SITE.z1], 0, 6));
  for (const a of CONCRETE.areas) group.add(ground(m.concreteDark, a, CONCRETE.top, 4));
  for (const a of ASPHALT.areas) group.add(ground(env.asphalt, a, ASPHALT.top, 9));
  // Ground paint draws first among the transparent things (before the dust, netting and the
  // scan's light sheet), in a fixed order: the mud and soil, then the tracks over them.
  let paint = -40;
  let track = -20;
  for (const [ax, az, bx, bz] of [
    [-12, 100, -11, 34],
    [-8, 100, -7.5, 34],
    [-12, 42, 40, 41],
    [-9, 44, 70, 43.5],
    [-30, 24, -14, 38],
    [-26, 30, 4, 30],
    [18, 30, 36, 40],
    [-40, 8, -32, 26],
    [26, -20, 40, -6],
    [-70, 70, -16, 70.5],
    [-8, 72, 30, 80],
    [-6, 74, 44, 82],
    [60, -20, 63, -44],
    [-40, 30, -36, 52],
    [-48.6, 16, -48.6, -26],
    [-47.2, 16, -47.4, -26],
    [12, -28.6, 54, -28.6],
    [12, -27.3, 54, -27.2],
  ] as const) {
    const t = tracks(env.tracks, ax, az, bx, bz, 2.6);
    t.renderOrder = track++;
    group.add(t);
  }

  // mud where the wheels turn and water stands; compacted soil where loads are tipped
  const decals: [THREE.Material, number, number, number, number, number][] = [
    [env.mud, -10, 95, 16, 11, 0.2],
    [env.mud, -10, 44, 18, 13, -0.4],
    [env.mud, -34, 22, 14, 11, 0.7],
    [env.mud, 40, 43, 20, 9, 0.1],
    [env.mud, -60, 68, 16, 9, -0.2],
    [env.compacted, 36, 80, 34, 14, 0],
    [env.compacted, 62, -48, 30, 22, 0.3],
    [env.compacted, -52, -54, 26, 16, -0.2],
    [env.compacted, -40, 55, 26, 12, 0.1],
    [env.compacted, 20, 66, 22, 16, 1.1],
    [env.mud, 60, 60, 12, 10, 0.5],
  ];
  for (const [mat, x, z, w, d, yaw] of decals) {
    const decal = patch(mat, x, z, w, d, yaw);
    decal.renderOrder = paint++;
    group.add(decal);
  }

  // --- plant ---------------------------------------------------------------------------------
  const plant: PlantMats = {
    yellow: env.plantYellow,
    white: env.plantWhite,
    grey: env.plantGrey,
    rubber: env.rubber,
    glass: env.cabGlass,
    steel: m.steel,
    galvanised: env.galvanised,
    concreteFoot: m.concreteDark,
  };
  const k = new Kit();
  k.at(-30, 0, -26, -0.35, () => towerCrane(k, plant, 70, 56));
  k.at(-36, 0, 14, -0.15, () => excavator(k, plant));
  k.at(-24, 0, 36, -0.5, () => dumpTruck(k, plant, env.plantYellow));
  k.at(14, 0, 43, Math.PI - 0.05, () => dumpTruck(k, plant, env.plantGrey));
  k.at(-48, 0, 70, Math.PI / 2 + 0.1, () => mixerTruck(k, plant));
  k.at(-56, 0, -36, 0.45, () => pumpTruck(k, plant));
  k.at(34, 0, -42, 2.45, () => mobileCrane(k, plant));

  // --- site furniture ---------------------------------------------------------------------------
  k.at(-74, 0, 84, 0, () => cabins(k, env.cabin, env.cabGlass, env.galvanised));
  const boxes = [env.containerA, env.containerB, env.containerC];
  for (let i = 0; i < 6; i++)
    k.at(-80, 0, 30 + i * 3.1, Math.PI / 2 + (i % 2) * 0.02, () =>
      container(k, boxes[i % 3] ?? env.containerA, env.plantGrey),
    );
  k.at(-58, 0, 22, 0.05, () => rebarBundle(k, m.rebar, m.timber));
  k.at(-58, 0, 26, -0.03, () => rebarBundle(k, m.rebar, m.timber));
  k.at(-44, 0, 22, 0, () => timberStack(k, m.timber));
  k.at(-44, 0, 26.5, 0.04, () => timberStack(k, m.timber));
  k.at(-36, 0, 20, 0, () => plywoodStack(k, m.timber, m.timber, 46));
  k.at(-36, 0, 22.6, 0.05, () => plywoodStack(k, m.timber, m.timber, 30));
  for (let i = 0; i < 4; i++)
    for (let j = 0; j < 2; j++)
      k.at(-50 + i * 1.6, 0, 52 + j * 1.4, 0, () => bagPallet(k, env.pallet, env.bags));
  k.at(-64, 0, 6, 0, () => pipes(k, m.concreteDark));
  k.at(-76, 0, -56, 0, () => foundations(k, m.concreteDark, m.rebar));
  k.at(-16, 0, 60, Math.PI / 2, () => jerseyBarriers(k, m.concreteDark, 8));
  k.at(-4, 0, 60, Math.PI / 2, () => jerseyBarriers(k, m.concreteDark, 8));
  k.at(26, 0, 34, 0.2, () => jerseyBarriers(k, m.concreteDark, 4));

  // --- materials, in working zones ---------------------------------------------------------------
  // south-east: three block bays (crushed concrete, sharp sand, topsoil), spill in front
  const stock: [THREE.Material, number][] = [
    [env.aggregate, 26],
    [env.sand, 36.4],
    [env.soil, 46.8],
  ];
  stock.forEach(([mat, x], i) => {
    k.at(x, 0, 86, Math.PI, () => bay(k, env.blocks, 9.6, 8));
    k.at(x, 0, 87, 0, () => k.add(mat, mound(3.8, 3.4, 2.6, 11 + i)));
    k.at(x + 0.8, 0, 82.4, 0.4, () => k.add(mat, mound(2.2, 1.4, 0.7, 21 + i)));
  });
  // north-east: stockpiles of topsoil, sand and aggregate from the dig
  k.at(64, 0, -50, 0.3, () => k.add(env.soil, mound(9, 6, 3.6, 31)));
  k.at(77, 0, -34, -0.2, () => k.add(env.sand, mound(5, 4, 2.2, 32)));
  k.at(50, 0, -58, 0.1, () => k.add(env.aggregate, mound(6, 4.5, 2.5, 33)));
  k.at(57, 0, -40, 0.6, () => k.add(env.aggregate, mound(2.4, 1.8, 0.8, 34)));
  // south-west: blocks and cement beside the bag pallets, empty pallets by the road
  for (let i = 0; i < 5; i++)
    for (let j = 0; j < 2; j++)
      k.at(-37 + i * 1.5, 0, 53.5 + j * 1.35, 0, () => blockPallet(k, env.pallet, env.blocks));
  for (let i = 0; i < 3; i++)
    for (let j = 0; j < 2; j++)
      k.at(-62 + i * 1.6, 0, 52 + j * 1.4, 0, () => bagPallet(k, env.pallet, env.cement));
  k.at(-29, 0, 60, 0.1, () => palletStack(k, env.pallet, 9));
  k.at(-27.5, 0, 60.4, -0.15, () => palletStack(k, env.pallet, 5));
  k.at(-58, 0, 30, -0.02, () => rebarBundle(k, m.rebar, m.timber));
  // north-west: formwork racked beside the foundations, a spare pipe stack in the south-east
  k.at(-50, 0, -57, 0.1, () => formwork(k, m.timber, env.galvanised));
  k.at(-45, 0, -57, 0.1, () => formwork(k, m.timber, env.galvanised));
  k.at(-46, 0, -51, 0, () => palletStack(k, env.pallet, 6));
  k.at(62, 0, 62, 0.3, () => pipes(k, m.concreteDark));
  k.at(70, 0, 70, -0.1, () => timberStack(k, m.timber));
  // and the scatter of a working day: loose blocks, a cement pallet at the pour point
  k.at(-20, 0, 48, 0.3, () => bagPallet(k, env.pallet, env.cement));
  for (const [x, z, a] of [
    [-21.5, 50.5, 0.4],
    [-19, 51.6, -0.2],
    [24, 72, 0.9],
  ] as const)
    k.box(env.blocks, 0.44, 0.215, 0.215, x, 0.11, z, new THREE.Euler(0, a, 0));

  // The boundary stands just inside the block, so the fence feet and hoarding posts rest on
  // the site's own ground rather than overhanging the road at the kerb.
  const IN = 0.35;
  // the open gate wing, swung back inside against the hoarding, clear of the haul road
  const wing = { x: -21.34, z: SITE.z1 - 1.79, yaw: -0.3 };

  // --- green debris netting on the fenced boundaries -----------------------------------------
  k.at(0, 0, SITE.z0 + IN, 0, () => netting(k, env.netting, 176));
  k.at(SITE.x0 + IN, 0, 17.5, Math.PI / 2, () => netting(k, env.netting, 171));
  k.at(wing.x, 0, wing.z, wing.yaw, () => netting(k, env.netting, 7));

  // --- boundary: hoarding on the street frontages, mesh fencing elsewhere, the gate --------
  k.at(-54, 0, SITE.z1 - IN, 0, () => hoarding(k, m.timber, env.galvanised, 68));
  k.at(46.5, 0, SITE.z1 - IN, 0, () => hoarding(k, m.timber, env.galvanised, 83));
  k.at(SITE.x1 - IN, 0, 17.5, Math.PI / 2, () => hoarding(k, m.timber, env.galvanised, 171));
  k.at(0, 0, SITE.z0 + IN, 0, () => fence(k, env.fenceMesh, env.galvanised, m.concreteDark, 176));
  k.at(SITE.x0 + IN, 0, 17.5, Math.PI / 2, () =>
    fence(k, env.fenceMesh, env.galvanised, m.concreteDark, 171),
  );
  k.at(-10, 0, SITE.z1 - IN, 0, () => {
    k.box(env.galvanised, 0.3, 3.2, 0.3, -8.2, 1.6, 0);
    k.box(env.galvanised, 0.3, 3.2, 0.3, 8.2, 1.6, 0);
  });
  k.at(wing.x, 0, wing.z, wing.yaw, () =>
    fence(k, env.fenceMesh, env.galvanised, m.concreteDark, 7),
  );
  // the sign on the hoarding's street face
  k.at(-26, 0, SITE.z1 - IN + 0.06, 0, () =>
    k.add(
      env.sign,
      new THREE.PlaneGeometry(4.8, 2.4),
      new THREE.Matrix4().makeTranslation(0, 1.6, 0),
    ),
  );

  const tiles = new Map<THREE.Material, number>([
    [m.timber, 2.4],
    [m.concreteDark, 2.4],
    [m.steel, 1.2],
    [env.blocks, 1.6],
    [env.aggregate, 3],
    [env.sand, 3],
    [env.soil, 3],
    [env.netting, 0.9],
  ]);
  group.add(k.build(tiles, shadows));

  // --- scaffold netting round the tower's unfinished top storeys -----------------------------
  // seen close against dark glass: a lighter, denser green so it reads as fabric, not glazing
  const wrapMat = env.netting.clone();
  wrapMat.color.set("#2f5a39");
  wrapMat.opacity = 0.97;
  const wk = new Kit();
  const base = PODIUM + (storeys - 3) * STOREY;
  const tall = 3 * STOREY + 1.1;
  for (const side of [-1, 1]) {
    wk.at(side * (TOWER_W / 2 + 1.1), base, 0, Math.PI / 2, () =>
      netting(wk, wrapMat, TOWER_D + 2.2, tall, 2.6),
    );
    wk.at(0, base, side * (TOWER_D / 2 + 1.1), 0, () =>
      netting(wk, wrapMat, TOWER_W + 2.2, tall, 2.6),
    );
  }
  const wrap = wk.build(new Map([[wrapMat, 0.9]]), shadows);
  group.add(wrap);

  // --- the working vehicles: built apart, so they can move -----------------------------------
  const vehicle = (build: (vk: Kit) => void) => {
    const vk = new Kit();
    build(vk);
    const g = vk.build(tiles, shadows);
    group.add(g);
    return g;
  };
  const mixer = vehicle((vk) => mixerTruck(vk, plant, false));
  mixer.rotation.y = Math.PI / 2; // cab toward −z: into the site
  const drum = new THREE.Mesh(mixerDrum(), env.plantWhite);
  drum.castShadow = shadows;
  const pivot = new THREE.Group();
  pivot.position.copy(MIXER_DRUM.pos);
  pivot.rotation.z = MIXER_DRUM.tilt;
  pivot.add(drum);
  mixer.add(pivot);
  const tipper = vehicle((vk) => dumpTruck(vk, plant, env.tipper));

  const update = (p: number) => {
    const a = shuttle(p * MIXER_ROUTE.cycles);
    mixer.position.set(
      MIXER_ROUTE.x,
      0,
      MIXER_ROUTE.from + (MIXER_ROUTE.to - MIXER_ROUTE.from) * a,
    );
    drum.rotation.y = p * 240; // the drum keeps turning, slowly, as it travels
    const b = shuttle(p * TIPPER_ROUTE.cycles + TIPPER_ROUTE.phase);
    tipper.position.set(
      TIPPER_ROUTE.from + (TIPPER_ROUTE.to - TIPPER_ROUTE.from) * b,
      0,
      TIPPER_ROUTE.z,
    );
    // the netting comes off the scaffold before the strip-out begins
    const on = 1 - smoothstep(0.25, 0.275, p);
    wrapMat.opacity = 0.97 * on;
    wrap.visible = on > 0.01;
  };
  update(0);

  // --- recovery yard: bays, sleepers, stillages, a skip --------------------------------------
  const yk = new Kit();
  yk.box(m.concreteDark, 28, 2.6, 0.9, 44, 1.3, -16.5);
  yk.box(m.concreteDark, 0.9, 2.6, 18, 30.5, 1.3, -7.5);
  yk.box(m.concreteDark, 0.9, 2.6, 14, 57.5, 1.3, -9.5);
  for (const x of [38.5, 42, 45.5, 48, 51.5, 54])
    for (const z of [19, 29]) yk.box(m.timber, 0.25, 0.22, 3.2, x, 0.11, z);
  for (const x of [41, 47])
    for (const z of [30.5, 33, 35.5]) yk.box(m.timber, 3.2, 0.2, 0.25, x + 0.5, 0.1, z);
  for (let rk = 0; rk < 6; rk++) {
    const x = 61 + (rk % 3) * 4.4;
    const z = 4 + Math.floor(rk / 3) * 3.8;
    yk.box(m.steel, 1.6, 0.16, 3.4, x, 0.08, z);
    for (const s of [-1, 1])
      for (const dz of [-1.5, 1.5])
        yk.box(m.steel, 0.08, 3, 0.08, x + s * 0.18, 1.5, z + dz, new THREE.Euler(0, 0, s * 0.12));
  }
  yk.box(env.containerB, 4.6, 0.12, 2.2, 68, 0.06, -3);
  for (const s of [-1, 1]) {
    yk.box(env.containerB, 4.6, 1.6, 0.1, 68, 0.85, -3 + s * 1.1);
    yk.box(env.containerB, 0.1, 1.6, 2.2, 68 + s * 2.3, 0.85, -3);
  }
  const yard = yk.build(tiles, shadows);
  yard.scale.y = 0.001;
  group.add(yard);

  // --- the scanner's light sheet -------------------------------------------------------------
  const sheet = new THREE.Mesh(
    new THREE.PlaneGeometry(52, 18).rotateY(Math.PI / 2).translate(0, 9, 1),
    env.scanSheet,
  );
  sheet.visible = false;
  sheet.renderOrder = 5;
  group.add(sheet);

  return {
    group,
    yard,
    sheet,
    update,
    dispose() {
      group.traverse((o) => {
        if (o instanceof THREE.Mesh) (o.geometry as THREE.BufferGeometry).dispose();
      });
      wrapMat.dispose();
    },
  };
}
