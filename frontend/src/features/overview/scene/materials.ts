/**
 * PBR materials for the scene, plus the ILLUSTRATIVE scan look shared by every debris
 * material: behind the sweep line a surface takes its category tint (a segmentation-style
 * fill), its silhouette rim lights up (a boundary) and a 0.5 m measurement grid appears;
 * at the line itself a thin structured-light stripe crosses every surface.
 * The tint comes from what each piece was built as. It is not model output.
 */

import * as THREE from "three";

import type { PbrSet } from "./assets";

export const scanUniforms = {
  uScanX: { value: -100 },
  /** 0 → 1 while scanning; the stripe and fills only exist when > 0 */
  uScanOn: { value: 0 },
  /** how much of the category fill remains (fades during recovery) */
  uFill: { value: 1 },
};

interface ScanOptions {
  tint?: string;
  /** stripe only (the ground) */
  stripeOnly?: boolean;
}

export function withScan<T extends THREE.MeshStandardMaterial>(material: T, opts: ScanOptions): T {
  const tint = new THREE.Color(opts.tint ?? "#ffffff");
  material.onBeforeCompile = (shader) => {
    shader.uniforms.uScanX = scanUniforms.uScanX;
    shader.uniforms.uScanOn = scanUniforms.uScanOn;
    shader.uniforms.uFill = scanUniforms.uFill;
    shader.uniforms.uTint = { value: tint };
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nvarying vec3 vScanWorld;")
      .replace(
        "#include <worldpos_vertex>",
        `#include <worldpos_vertex>
        {
          vec4 sw = vec4(transformed, 1.0);
          #ifdef USE_INSTANCING
            sw = instanceMatrix * sw;
          #endif
          vScanWorld = (modelMatrix * sw).xyz;
        }`,
      );
    shader.fragmentShader = shader.fragmentShader
      .replace(
        "#include <common>",
        `#include <common>
        varying vec3 vScanWorld;
        uniform float uScanX;
        uniform float uScanOn;
        uniform float uFill;
        uniform vec3 uTint;`,
      )
      .replace(
        "#include <emissivemap_fragment>",
        `#include <emissivemap_fragment>
        if (uScanOn > 0.0) {
          float d = vScanWorld.x - uScanX;
          float stripe = (1.0 - smoothstep(0.0, 0.05, abs(d))) * uScanOn;
          float halo = exp(-abs(d) * 2.2) * 0.35 * uScanOn;
          totalEmissiveRadiance += vec3(1.0, 0.93, 0.8) * (stripe * 3.0 + halo * 0.4);
          ${
            opts.stripeOnly
              ? ""
              : `
          float behind = (1.0 - smoothstep(-0.2, 0.2, d)) * uScanOn * uFill;
          vec3 viewDir = normalize(vViewPosition);
          float rim = pow(1.0 - clamp(abs(dot(normal, viewDir)), 0.0, 1.0), 2.5);
          vec2 gp = abs(fract(vScanWorld.xz * 2.0 + 0.5) - 0.5);
          float grid = 1.0 - smoothstep(0.0, 0.035, min(gp.x, gp.y));
          diffuseColor.rgb = mix(diffuseColor.rgb, diffuseColor.rgb * 0.7 + uTint * 0.3, behind * 0.45);
          totalEmissiveRadiance += uTint * behind * (0.025 + rim * 0.42 + grid * 0.1);
          totalEmissiveRadiance += uTint * halo;`
          }
        }`,
      );
  };
  material.customProgramCacheKey = () => (opts.stripeOnly ? "scan-stripe" : "scan-full");
  return material;
}

export interface Materials {
  concrete: THREE.MeshStandardMaterial;
  concreteDark: THREE.MeshStandardMaterial;
  steel: THREE.MeshStandardMaterial;
  rebar: THREE.MeshStandardMaterial;
  timber: THREE.MeshStandardMaterial;
  glass: THREE.MeshStandardMaterial;
  frame: THREE.MeshStandardMaterial;
  ground: THREE.MeshStandardMaterial;
  crane: THREE.MeshStandardMaterial;
  hoarding: THREE.MeshStandardMaterial;
  cabin: THREE.MeshStandardMaterial;
  all: THREE.Material[];
}

function pbr(set: PbrSet, params: THREE.MeshStandardMaterialParameters) {
  return new THREE.MeshStandardMaterial({
    map: set.map,
    normalMap: set.normalMap,
    aoMap: set.arm,
    roughnessMap: set.arm,
    metalnessMap: set.arm,
    ...params,
  });
}

export function createMaterials(a: {
  concrete: PbrSet;
  steel: PbrSet;
  plywood: PbrSet;
  ground: PbrSet;
}): Materials {
  const tints = { concrete: "#8fb6c8", steel: "#e0a456", timber: "#9cc07f", other: "#c4a5d8" };
  const concrete = withScan(
    pbr(a.concrete, {
      color: "#c9c4ba",
      roughness: 1,
      metalness: 0,
      normalScale: new THREE.Vector2(0.9, 0.9),
    }),
    { tint: tints.concrete },
  );
  const concreteDark = pbr(a.concrete, { color: "#8d8981", roughness: 1, metalness: 0 });
  const steel = withScan(
    pbr(a.steel, {
      color: "#7c8286",
      roughness: 0.9,
      metalness: 0.85,
      envMapIntensity: 0.9,
      normalScale: new THREE.Vector2(0.5, 0.5),
    }),
    { tint: tints.steel },
  );
  const rebar = withScan(
    new THREE.MeshStandardMaterial({ color: "#5a4535", roughness: 0.75, metalness: 0.6 }),
    { tint: tints.steel },
  );
  const timber = withScan(pbr(a.plywood, { color: "#e6d2b4", roughness: 1, metalness: 0 }), {
    tint: tints.timber,
  });
  const glass = withScan(
    new THREE.MeshStandardMaterial({
      color: "#2f4450",
      roughness: 0.04,
      metalness: 0.9,
      envMapIntensity: 1.4,
      transparent: true,
      opacity: 0.82,
    }),
    { tint: tints.other },
  );
  const frame = withScan(
    new THREE.MeshStandardMaterial({ color: "#2b2f33", roughness: 0.45, metalness: 0.8 }),
    { tint: tints.other },
  );
  const ground = withScan(
    pbr(a.ground, {
      color: "#b3aa9c",
      roughness: 1,
      metalness: 0,
      normalScale: new THREE.Vector2(1.2, 1.2),
    }),
    { stripeOnly: true },
  );
  const crane = new THREE.MeshStandardMaterial({
    color: "#c79a3c",
    roughness: 0.55,
    metalness: 0.45,
  });
  const hoarding = pbr(a.plywood, { color: "#5b6064", roughness: 1, metalness: 0 });
  const cabin = new THREE.MeshStandardMaterial({
    color: "#7f878c",
    roughness: 0.6,
    metalness: 0.3,
  });
  const all = [
    concrete,
    concreteDark,
    steel,
    rebar,
    timber,
    glass,
    frame,
    ground,
    crane,
    hoarding,
    cabin,
  ];
  return {
    concrete,
    concreteDark,
    steel,
    rebar,
    timber,
    glass,
    frame,
    ground,
    crane,
    hoarding,
    cabin,
    all,
  };
}

/**
 * Planar UVs in metres from each face's dominant axis, so textures keep their real scale on
 * every piece (no stretching on long beams or thin slabs). `tile` is metres per texture.
 */
export function metricUV(geo: THREE.BufferGeometry, tile: number): THREE.BufferGeometry {
  const g = geo.index ? geo.toNonIndexed() : geo;
  g.computeVertexNormals();
  const pos = g.getAttribute("position");
  const nor = g.getAttribute("normal");
  const uv = new Float32Array(pos.count * 2);
  for (let i = 0; i < pos.count; i++) {
    const ax = Math.abs(nor.getX(i));
    const ay = Math.abs(nor.getY(i));
    const az = Math.abs(nor.getZ(i));
    let u: number;
    let v: number;
    if (ay >= ax && ay >= az) {
      u = pos.getX(i);
      v = pos.getZ(i);
    } else if (ax >= az) {
      u = pos.getZ(i);
      v = pos.getY(i);
    } else {
      u = pos.getX(i);
      v = pos.getY(i);
    }
    uv[i * 2] = u / tile;
    uv[i * 2 + 1] = v / tile;
  }
  g.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
  return g;
}
