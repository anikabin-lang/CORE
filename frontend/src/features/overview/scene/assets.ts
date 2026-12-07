/**
 * Scene assets: CC0 textures and an HDRI from Poly Haven (see public/scene/LICENSES.md).
 * Progress is real: the share of files actually loaded, reported by THREE.LoadingManager.
 */

import * as THREE from "three";
import { HDRLoader } from "three/examples/jsm/loaders/HDRLoader.js";

export interface PbrSet {
  map: THREE.Texture;
  normalMap: THREE.Texture;
  /** ambient occlusion (r), roughness (g), metalness (b) */
  arm: THREE.Texture;
}

export interface SceneAssets {
  sky: THREE.DataTexture | null;
  sunDirection: THREE.Vector3;
  concrete: PbrSet;
  steel: PbrSet;
  plywood: PbrSet;
  ground: PbrSet;
  asphalt: PbrSet;
  gravel: PbrSet;
}

const BASE = "/scene/";

export async function loadAssets(
  renderer: THREE.WebGLRenderer,
  lite: boolean,
  onProgress: (loaded: number, total: number) => void,
): Promise<SceneAssets> {
  const manager = new THREE.LoadingManager();
  manager.onProgress = (_url, loaded, total) => onProgress(loaded, total);
  const tex = new THREE.TextureLoader(manager);
  const anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());

  const load = (name: string, colour: boolean) =>
    tex.loadAsync(`${BASE}${name}`).then((t) => {
      t.wrapS = t.wrapT = THREE.RepeatWrapping;
      t.anisotropy = anisotropy;
      if (colour) t.colorSpace = THREE.SRGBColorSpace;
      return t;
    });
  const set = async (name: string): Promise<PbrSet> => {
    const [map, normalMap, arm] = await Promise.all([
      load(`${name}_diff.jpg`, true),
      load(`${name}_nor_gl.jpg`, false),
      load(`${name}_arm.jpg`, false),
    ]);
    return { map, normalMap, arm };
  };

  const skyPromise: Promise<THREE.DataTexture | null> = lite
    ? Promise.resolve(null)
    : new HDRLoader(manager)
        .setDataType(THREE.FloatType)
        .loadAsync(`${BASE}industrial_sunset_02_puresky_1k.hdr`)
        .then((t) => {
          t.mapping = THREE.EquirectangularReflectionMapping;
          return t;
        });

  const [sky, concrete, steel, plywood, ground, asphalt, gravel] = await Promise.all([
    skyPromise,
    set("rough_concrete"),
    set("metal_plate"),
    set("plywood"),
    set("concrete_debris"),
    set("aerial_asphalt_01"),
    set("gravelly_sand"),
  ]);
  return {
    sky,
    sunDirection: sky ? brightestDirection(sky) : new THREE.Vector3(-0.6, 0.32, 0.4).normalize(),
    concrete,
    steel,
    plywood,
    ground,
    asphalt,
    gravel,
  };
}

/** The sun, found as the brightest texel of the HDRI, so shadows agree with the sky. */
function brightestDirection(t: THREE.DataTexture): THREE.Vector3 {
  const { width, height, data } = t.image as { width: number; height: number; data: Float32Array };
  let best = -1;
  let bx = 0;
  let by = 0;
  for (let y = 0; y < height / 2; y++) {
    for (let x = 0; x < width; x++) {
      const o = (y * width + x) * 4;
      const l = (data[o] ?? 0) * 0.2126 + (data[o + 1] ?? 0) * 0.7152 + (data[o + 2] ?? 0) * 0.0722;
      if (l > best) {
        best = l;
        bx = x;
        by = y;
      }
    }
  }
  // equirectangular: u → longitude, v → latitude (row 0 is straight up; flipY is false)
  const phi = (bx / width) * Math.PI * 2;
  const theta = (by / height) * Math.PI;
  const dir = new THREE.Vector3(
    -Math.sin(theta) * Math.cos(phi),
    Math.cos(theta),
    Math.sin(theta) * Math.sin(phi),
  );
  // keep shadows long but readable: clamp the elevation
  const flat = new THREE.Vector3(dir.x, 0, dir.z).normalize();
  const elevation = THREE.MathUtils.clamp(Math.asin(dir.y), 0.28, 0.6);
  return flat.multiplyScalar(Math.cos(elevation)).setY(Math.sin(elevation)).normalize();
}
