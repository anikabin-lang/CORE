/**
 * Materials for the environment: roads, site ground, plant, fencing, cabins, the city.
 * Procedural textures (facades, fence mesh, tyre tracks, signage) are drawn once on canvases.
 */

import * as THREE from "three";

import type { SceneAssets } from "./assets";
import { rng } from "./building";
import { withScan } from "./materials";

export interface EnvMaterials {
  asphalt: THREE.MeshStandardMaterial;
  gravel: THREE.MeshStandardMaterial;
  pavement: THREE.MeshStandardMaterial;
  /** the city's roads: asphalt with its lane lines painted in from an `aLane` attribute */
  roadway: THREE.MeshStandardMaterial;
  tracks: THREE.MeshStandardMaterial;
  plantYellow: THREE.MeshStandardMaterial;
  plantWhite: THREE.MeshStandardMaterial;
  plantGrey: THREE.MeshStandardMaterial;
  rubber: THREE.MeshStandardMaterial;
  cabGlass: THREE.MeshStandardMaterial;
  barrierRed: THREE.MeshStandardMaterial;
  fenceMesh: THREE.MeshStandardMaterial;
  galvanised: THREE.MeshStandardMaterial;
  containerA: THREE.MeshStandardMaterial;
  containerB: THREE.MeshStandardMaterial;
  containerC: THREE.MeshStandardMaterial;
  cabin: THREE.MeshStandardMaterial;
  sign: THREE.MeshStandardMaterial;
  facades: THREE.MeshStandardMaterial[];
  roof: THREE.MeshStandardMaterial;
  pallet: THREE.MeshStandardMaterial;
  bags: THREE.MeshStandardMaterial;
  /** green debris netting on the fences and the scaffold */
  netting: THREE.MeshStandardMaterial;
  /** grey paper cement bags */
  cement: THREE.MeshStandardMaterial;
  /** dense concrete blocks */
  blocks: THREE.MeshStandardMaterial;
  /** stockpiles: crushed aggregate, sharp sand, topsoil */
  aggregate: THREE.MeshStandardMaterial;
  sand: THREE.MeshStandardMaterial;
  soil: THREE.MeshStandardMaterial;
  /** ground decals: wet mud and compacted soil */
  mud: THREE.MeshStandardMaterial;
  compacted: THREE.MeshStandardMaterial;
  /** the city's planting */
  grass: THREE.MeshStandardMaterial;
  foliage: THREE.MeshStandardMaterial;
  bark: THREE.MeshStandardMaterial;
  /** a dump truck's tipper, painted to be seen */
  tipper: THREE.MeshStandardMaterial;
  scanSheet: THREE.MeshBasicMaterial;
  all: THREE.Material[];
  textures: THREE.Texture[];
}

function canvas(w: number, h: number, draw: (c: CanvasRenderingContext2D) => void) {
  const el = document.createElement("canvas");
  el.width = w;
  el.height = h;
  const ctx = el.getContext("2d");
  if (ctx) draw(ctx);
  const t = new THREE.CanvasTexture(el);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.anisotropy = 8;
  return t;
}

/** An office/residential facade: storey bands, window bays, a few lit or blinded windows. */
function facadeTexture(seed: number, wall: string, glass: string, bays: number) {
  const r = rng(seed);
  const t = canvas(256, 256, (c) => {
    c.fillStyle = wall;
    c.fillRect(0, 0, 256, 256);
    const rows = 4;
    const bw = 256 / bays;
    const bh = 256 / rows;
    for (let y = 0; y < rows; y++)
      for (let x = 0; x < bays; x++) {
        const v = r();
        c.fillStyle = v > 0.93 ? "#c9b48c" : v > 0.75 ? "#3d4851" : glass;
        c.fillRect(x * bw + bw * 0.14, y * bh + bh * 0.22, bw * 0.72, bh * 0.58);
        c.fillStyle = "rgba(255,255,255,0.06)";
        c.fillRect(x * bw + bw * 0.14, y * bh + bh * 0.22, bw * 0.72, bh * 0.08);
      }
    c.fillStyle = "rgba(0,0,0,0.12)";
    for (let y = 0; y < rows; y++) c.fillRect(0, y * bh + bh * 0.86, 256, bh * 0.05);
  });
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

/**
 * Lane lines painted by the road surface itself: a dashed centre line and solid edge lines,
 * from a per-vertex lane coordinate (across, along, painted). Drawn in the same fragment as
 * the asphalt, they cannot fight it for depth the way separate strips laid on top did, and
 * they fade by coverage as they shrink below a pixel instead of shimmering.
 */
function laneLines(m: THREE.MeshStandardMaterial): THREE.MeshStandardMaterial {
  m.onBeforeCompile = (shader) => {
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nattribute vec3 aLane;\nvarying vec3 vLane;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvLane = aLane;");
    shader.fragmentShader = shader.fragmentShader
      .replace(
        "#include <common>",
        `#include <common>
varying vec3 vLane;
// coverage of a line of half-width w at distance d, over a pixel footprint f
float laneLine(float d, float w, float f) {
  f = max(f, 1e-4);
  return clamp(0.5 + (w - d) / f, 0.0, 1.0) * min(1.0, 2.0 * w / f);
}`,
      )
      .replace(
        "#include <map_fragment>",
        `#include <map_fragment>
{
  float across = abs(vLane.x);
  float fa = fwidth(vLane.x);
  float fl = fwidth(vLane.y);
  // 3.5 m dashes every 9 m
  float t = mod(vLane.y, 9.0);
  float dash = clamp(0.5 + min(t, 3.5 - t) / max(fl, 1e-4), 0.0, 1.0) * min(1.0, 3.5 / max(fl, 1e-4));
  float paint = laneLine(across, 0.1, fa) * dash + laneLine(abs(across - 6.4), 0.075, fa);
  diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.69, 0.67, 0.6), clamp(paint, 0.0, 1.0) * 0.85 * vLane.z);
}`,
      );
  };
  m.customProgramCacheKey = () => "roadway-lanes";
  return m;
}

export function createEnvMaterials(a: SceneAssets): EnvMaterials {
  const textures: THREE.Texture[] = [];
  const keep = <T extends THREE.Texture>(t: T) => {
    textures.push(t);
    return t;
  };
  const pbr = (set: SceneAssets["asphalt"], params: THREE.MeshStandardMaterialParameters) =>
    new THREE.MeshStandardMaterial({
      map: set.map,
      normalMap: set.normalMap,
      aoMap: set.arm,
      roughnessMap: set.arm,
      metalnessMap: set.arm,
      ...params,
    });
  const paint = (color: string, roughness = 0.5, metalness = 0.35) =>
    new THREE.MeshStandardMaterial({ color, roughness, metalness });

  const asphalt = pbr(a.asphalt, { color: "#8c8a86", roughness: 1, metalness: 0 });
  const gravel = withScan(pbr(a.gravel, { color: "#a39c91", roughness: 1, metalness: 0 }), {
    stripeOnly: true,
  });
  const pavement = pbr(a.ground, { color: "#9d978c", roughness: 1, metalness: 0 });
  const roadway = laneLines(asphalt.clone());

  const trackTex = keep(
    canvas(64, 512, (c) => {
      c.clearRect(0, 0, 64, 512);
      const r = rng(5);
      for (const x0 of [10, 46]) {
        for (let y = 0; y < 512; y += 6) {
          c.fillStyle = `rgba(48,40,32,${0.35 + r() * 0.3})`;
          c.fillRect(x0 + (r() - 0.5) * 2, y, 9, 3);
        }
      }
    }),
  );
  const tracks = new THREE.MeshStandardMaterial({
    map: trackTex,
    transparent: true,
    depthWrite: false,
    roughness: 1,
  });

  const fenceTex = keep(
    canvas(128, 128, (c) => {
      c.clearRect(0, 0, 128, 128);
      c.strokeStyle = "#ffffff";
      c.lineWidth = 2;
      for (let i = 0; i <= 128; i += 16) {
        c.beginPath();
        c.moveTo(i, 0);
        c.lineTo(i, 128);
        c.stroke();
      }
      for (let i = 0; i <= 128; i += 32) {
        c.beginPath();
        c.moveTo(0, i);
        c.lineTo(128, i);
        c.stroke();
      }
    }),
  );
  const fenceMesh = new THREE.MeshStandardMaterial({
    color: "#b9bdbf",
    alphaMap: fenceTex,
    alphaTest: 0.5,
    side: THREE.DoubleSide,
    metalness: 0.7,
    roughness: 0.5,
  });

  const signTex = keep(
    canvas(512, 256, (c) => {
      c.fillStyle = "#1c1f22";
      c.fillRect(0, 0, 512, 256);
      c.fillStyle = "#d4901f";
      c.fillRect(0, 0, 18, 256);
      c.fillStyle = "#f0eee9";
      c.font = "600 44px ui-monospace, Menlo, monospace";
      c.fillText("SITE 14", 48, 80);
      c.font = "400 26px ui-monospace, Menlo, monospace";
      c.fillText("CONTROLLED DEMOLITION", 48, 130);
      c.fillText("ALL VISITORS REPORT TO", 48, 172);
      c.fillText("THE SITE OFFICE", 48, 206);
    }),
  );
  signTex.colorSpace = THREE.SRGBColorSpace;
  const sign = new THREE.MeshStandardMaterial({ map: signTex, roughness: 0.6 });

  const facades = [
    facadeTexture(21, "#b7b1a6", "#33414a", 4),
    facadeTexture(22, "#8f8a82", "#2c3840", 6),
    facadeTexture(23, "#c8c2b6", "#3a4954", 5),
    facadeTexture(24, "#6f747a", "#26323a", 8),
  ].map((t) => {
    keep(t);
    return new THREE.MeshStandardMaterial({ map: t, roughness: 0.85, metalness: 0.05 });
  });

  // debris netting: a tight green weave, a little open, so the fence still shows through
  const netTex = keep(
    canvas(64, 64, (c) => {
      c.clearRect(0, 0, 64, 64);
      const r = rng(31);
      for (let y = 0; y < 64; y += 2) {
        c.fillStyle = `rgba(255,255,255,${0.82 + r() * 0.15})`;
        c.fillRect(0, y, 64, 1);
      }
      for (let x = 0; x < 64; x += 3) {
        c.fillStyle = `rgba(255,255,255,${0.7 + r() * 0.2})`;
        c.fillRect(x, 0, 1, 64);
      }
    }),
  );
  const netting = new THREE.MeshStandardMaterial({
    color: "#30573a",
    alphaMap: netTex,
    transparent: true,
    opacity: 0.9,
    depthWrite: false,
    side: THREE.DoubleSide,
    roughness: 1,
    metalness: 0,
    envMapIntensity: 0.35,
  });

  // decals for the ground: soft-edged blotches, drawn once
  const blotch = (seed: number, rgb: string, density: number) =>
    keep(
      canvas(256, 256, (c) => {
        c.clearRect(0, 0, 256, 256);
        const r = rng(seed);
        for (let i = 0; i < density; i++) {
          const x = 128 + (r() - 0.5) * 150;
          const y = 128 + (r() - 0.5) * 150;
          const rad = 18 + r() * 46;
          const g = c.createRadialGradient(x, y, 0, x, y, rad);
          g.addColorStop(0, `rgba(${rgb},${0.22 + r() * 0.2})`);
          g.addColorStop(1, `rgba(${rgb},0)`);
          c.fillStyle = g;
          c.fillRect(x - rad, y - rad, rad * 2, rad * 2);
        }
      }),
    );
  const decal = (map: THREE.Texture, roughness: number) => {
    map.wrapS = map.wrapT = THREE.ClampToEdgeWrapping;
    map.colorSpace = THREE.SRGBColorSpace;
    return new THREE.MeshStandardMaterial({
      map,
      transparent: true,
      depthWrite: false,
      roughness,
    });
  };
  const mud = decal(blotch(41, "52,40,28", 26), 0.55);
  const compacted = decal(blotch(42, "150,128,96", 22), 1);

  // grass: mown, a little uneven
  const grassTex = keep(
    canvas(128, 128, (c) => {
      c.fillStyle = "#4e6334";
      c.fillRect(0, 0, 128, 128);
      const r = rng(51);
      for (let i = 0; i < 900; i++) {
        const t = r();
        c.fillStyle = t < 0.4 ? "#465a2e" : t < 0.75 ? "#5a6f3c" : "#6b7650";
        c.globalAlpha = 0.35 + r() * 0.4;
        c.fillRect(r() * 128, r() * 128, 2 + r() * 6, 2 + r() * 6);
      }
      c.globalAlpha = 1;
    }),
  );
  grassTex.colorSpace = THREE.SRGBColorSpace;

  const scanSheet = new THREE.MeshBasicMaterial({
    color: "#fff1d6",
    transparent: true,
    opacity: 0.12,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.AdditiveBlending,
    fog: false,
  });

  const mats = {
    asphalt,
    gravel,
    pavement,
    roadway,
    tracks,
    plantYellow: paint("#d6a12a", 0.45, 0.3),
    plantWhite: paint("#d9dbdb", 0.4, 0.25),
    plantGrey: paint("#4e5458", 0.55, 0.5),
    rubber: paint("#1d1f21", 0.9, 0),
    cabGlass: new THREE.MeshStandardMaterial({ color: "#1e272d", roughness: 0.08, metalness: 0.9 }),
    barrierRed: paint("#b7412f", 0.6, 0.1),
    fenceMesh,
    galvanised: paint("#9ea3a6", 0.45, 0.8),
    containerA: paint("#3f5767", 0.6, 0.45),
    containerB: paint("#8a3b2b", 0.65, 0.45),
    containerC: paint("#5d6a4f", 0.6, 0.45),
    cabin: paint("#c9cbc8", 0.55, 0.2),
    sign,
    facades,
    roof: paint("#5d5a56", 0.95, 0),
    pallet: new THREE.MeshStandardMaterial({
      map: a.plywood.map,
      color: "#b39468",
      roughness: 0.95,
    }),
    bags: paint("#cfc6b3", 0.95, 0),
    netting,
    cement: paint("#a9aaa6", 0.95, 0),
    blocks: pbr(a.concrete, { color: "#b7b3aa", roughness: 1, metalness: 0 }),
    aggregate: pbr(a.ground, { color: "#aaa59c", roughness: 1, metalness: 0 }),
    sand: pbr(a.gravel, { color: "#e7c995", roughness: 1, metalness: 0 }),
    soil: pbr(a.gravel, { color: "#7a5a40", roughness: 1, metalness: 0 }),
    mud,
    compacted,
    grass: new THREE.MeshStandardMaterial({
      map: grassTex,
      color: "#d9d9d4",
      roughness: 1,
      envMapIntensity: 0.6,
    }),
    foliage: new THREE.MeshStandardMaterial({ color: "#ffffff", roughness: 0.92, metalness: 0 }),
    bark: paint("#4a3f35", 1, 0),
    tipper: paint("#c4552c", 0.5, 0.3),
    scanSheet,
  };
  const all: THREE.Material[] = Object.values(mats).flatMap((m) => (Array.isArray(m) ? m : [m]));
  return { ...mats, all, textures };
}
