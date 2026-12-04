/**
 * The landing page's 3D scene. Builds the site, the tower and the yard; renders on demand
 * (never an idle loop) as a pure function of scroll progress; reports where its annotation
 * anchors are on screen so the page can draw labels in HTML.
 */

import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { GTAOPass } from "three/examples/jsm/postprocessing/GTAOPass.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { ShaderPass } from "three/examples/jsm/postprocessing/ShaderPass.js";

import { cameraAt, clamp01, fovAt, scanPlaneX, smoothstep } from "../choreography";

import { loadAssets } from "./assets";
import { buildTower } from "./building";
import { buildCity } from "./city";
import { buildDebris } from "./debris";
import { Dust } from "./dust";
import { createEnvMaterials } from "./envMaterials";
import { createMaterials, scanUniforms } from "./materials";
import { Pieces, ZONES } from "./pieces";
import { buildSite } from "./site";

export interface ScreenPoint {
  x: number;
  y: number;
  visible: boolean;
}

export interface FrameInfo {
  /** scan annotation anchors, in the order of `anchorKinds` */
  anchors: ScreenPoint[];
  /** recovery yard zones, by category */
  zones: ScreenPoint[];
}

export interface SceneOptions {
  canvas: HTMLCanvasElement;
  lite: boolean;
  onProgress: (loaded: number, total: number) => void;
  onFrame: (info: FrameInfo) => void;
}

export interface CoreScene {
  /** what each annotation anchor is: [category index, piece kind] */
  anchorKinds: [number, string][];
  setProgress(p: number): void;
  /** the arrival move after loading, 0 → 1 */
  setIntro(t: number): void;
  resize(width: number, height: number): void;
  dispose(): void;
}

const GrainVignette = {
  uniforms: {
    tDiffuse: { value: null },
    uTime: { value: 0 },
    uVignette: { value: 1 },
    // the grade: a moderate lift in saturation and a gentle S-curve on contrast
    uSaturation: { value: 1.16 },
    uContrast: { value: 1.07 },
  },
  vertexShader:
    "varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }",
  fragmentShader: `varying vec2 vUv; uniform sampler2D tDiffuse; uniform float uTime; uniform float uVignette;
    uniform float uSaturation; uniform float uContrast;
    float h(vec2 p){ return fract(sin(dot(p, vec2(12.9898,78.233)) + uTime) * 43758.5453); }
    void main(){
      vec4 c = texture2D(tDiffuse, vUv);
      float l = dot(c.rgb, vec3(0.2126, 0.7152, 0.0722));
      c.rgb = clamp(mix(vec3(l), c.rgb, uSaturation), 0.0, 1.0);
      c.rgb = clamp((c.rgb - 0.5) * uContrast + 0.5, 0.0, 1.0);
      vec2 q = vUv - 0.5;
      float v = smoothstep(0.95, 0.25, length(q * vec2(1.05, 1.2)));
      c.rgb *= mix(1.0, mix(0.72, 1.0, v), uVignette);
      c.rgb += (h(vUv * 1024.0) - 0.5) * 0.022;
      gl_FragColor = c;
    }`,
};

export async function createScene(opts: SceneOptions): Promise<CoreScene> {
  const { canvas, lite } = opts;
  const renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: lite,
    powerPreference: "high-performance",
    stencil: false,
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, lite ? 1.25 : 1.75));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.06;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;

  const assets = await loadAssets(renderer, lite, opts.onProgress);
  const scene = new THREE.Scene();
  const disposables: { dispose(): void }[] = [];
  const pmrem = new THREE.PMREMGenerator(renderer);
  disposables.push(pmrem);

  if (assets.sky) {
    const env = pmrem.fromEquirectangular(assets.sky).texture;
    disposables.push(env, assets.sky);
    scene.environment = env;
    scene.environmentIntensity = 0.55;
    scene.background = assets.sky;
    scene.backgroundBlurriness = 0.035;
    scene.backgroundIntensity = 0.85;
  } else {
    const env = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    disposables.push(env);
    scene.environment = env;
    scene.environmentIntensity = 0.35;
    scene.background = new THREE.Color("#b7a58f");
  }
  // atmospheric depth, a little lighter and less beige than before, so colour carries
  const FOG = 0.00094;
  const fog = new THREE.FogExp2("#b5b2aa", FOG);
  scene.fog = fog;

  const sun = new THREE.DirectionalLight("#ffd6a6", 3.45);
  sun.position
    .copy(assets.sunDirection)
    .multiplyScalar(220)
    .add(new THREE.Vector3(5, 0, 12));
  sun.target.position.set(5, 0, 12);
  sun.castShadow = true;
  sun.shadow.mapSize.set(lite ? 1024 : 4096, lite ? 1024 : 4096);
  Object.assign(sun.shadow.camera, {
    left: -95,
    right: 95,
    top: 95,
    bottom: -95,
    near: 60,
    far: 440,
  });
  sun.shadow.camera.updateProjectionMatrix();
  sun.shadow.bias = -0.0003;
  sun.shadow.normalBias = 0.035;
  scene.add(sun, sun.target);

  scene.add(new THREE.HemisphereLight("#bfd2e2", "#6e5a42", 0.55));

  const mats = createMaterials(assets);
  disposables.push(...mats.all);
  for (const set of [assets.concrete, assets.steel, assets.plywood, assets.ground])
    disposables.push(set.map, set.normalMap, set.arm);

  const env = createEnvMaterials(assets);
  disposables.push(...env.all, ...env.textures);
  for (const set of [assets.asphalt, assets.gravel])
    disposables.push(set.map, set.normalMap, set.arm);

  const city = buildCity(env, mats.ground, lite);
  scene.add(city);
  const tower = buildTower(mats, lite);
  const site = buildSite(mats, env, lite, tower.storeys);
  scene.add(site.group);
  const pieces = new Pieces(tower, buildDebris(mats, lite), lite);
  pieces.meshes.forEach((m) => scene.add(m));
  const anchors = pieces.anchors();
  const dust = new Dust(lite);
  scene.add(dust.group);
  const dustLayer = dust.group;
  const sheetLayer = site.sheet;

  const camera = new THREE.PerspectiveCamera(36, 16 / 9, 0.5, 2600);

  // post-processing on capable devices: MSAA, ambient occlusion, output, grain + vignette
  let composer: EffectComposer | null = null;
  let gtao: GTAOPass | null = null;
  const grain = new ShaderPass(GrainVignette);
  if (!lite) {
    const target = new THREE.WebGLRenderTarget(16, 16, { type: THREE.HalfFloatType, samples: 4 });
    composer = new EffectComposer(renderer, target);
    composer.addPass(new RenderPass(scene, camera));
    gtao = new GTAOPass(scene, camera, 16, 16);
    gtao.updateGtaoMaterial({
      radius: 0.9,
      distanceExponent: 1.4,
      thickness: 1.2,
      scale: 1.1,
      samples: 12,
    });
    gtao.updatePdMaterial({
      lumaPhi: 10,
      depthPhi: 2,
      normalPhi: 3,
      radius: 6,
      rings: 2,
      samples: 12,
    });
    gtao.blendIntensity = 0.85;
    // ambient occlusion must not see the soft, transparent layers (dust, the scan sheet):
    // they are hidden while it renders its depth and normals
    const occlusion = gtao;
    const renderAO = occlusion.render.bind(occlusion);
    occlusion.render = (...args: Parameters<GTAOPass["render"]>) => {
      const dustOn = dustLayer.visible;
      const sheetOn = sheetLayer.visible;
      dustLayer.visible = false;
      sheetLayer.visible = false;
      renderAO(...args);
      dustLayer.visible = dustOn;
      sheetLayer.visible = sheetOn;
    };
    composer.addPass(gtao);
    composer.addPass(new OutputPass());
    composer.addPass(grain);
  } else {
    // phones and tablets: no ambient occlusion, but the same grade (and light MSAA, since the
    // canvas's own antialiasing does not reach an offscreen target)
    const target = new THREE.WebGLRenderTarget(16, 16, { type: THREE.HalfFloatType, samples: 2 });
    composer = new EffectComposer(renderer, target);
    composer.addPass(new RenderPass(scene, camera));
    composer.addPass(new OutputPass());
    const vignette = grain.uniforms.uVignette;
    if (vignette) vignette.value = 0; // as before on small screens: no vignette
    composer.addPass(grain);
  }

  let width = 16;
  let height = 9;
  let progress = 0;
  let intro = 0;
  let lastP = -1;
  let raf = 0;
  let disposed = false;
  const proj = new THREE.Vector3();
  const lift = new THREE.Vector3(0, 0.5, 0);

  const project = (world: THREE.Vector3, show: boolean): ScreenPoint => {
    proj.copy(world).project(camera);
    const on = show && proj.z < 1 && Math.abs(proj.x) < 1.1 && Math.abs(proj.y) < 1.1;
    return { x: ((proj.x + 1) / 2) * width, y: ((1 - proj.y) / 2) * height, visible: on };
  };

  function frame() {
    raf = 0;
    if (disposed) return;
    const p = progress;
    const aspect = width / Math.max(1, height);
    const cam = cameraAt(p, aspect, intro);
    // Clear air from above: no haze over the city in the opening view, so it is sharp to its
    // edges. The haze gathers as the camera comes down to the site, where it only softens the
    // far horizon.
    fog.density = FOG * smoothstep(0.02, 0.2, p);
    camera.fov = fovAt(p, aspect);
    camera.position.set(...cam.pos);
    camera.lookAt(...cam.target);
    // portrait: lift the subject into the upper part of the frame; the text sits below it
    if (aspect < 0.85) camera.setViewOffset(width, height, 0, height * 0.17, width, height);
    else camera.clearViewOffset();
    // The near plane follows the camera's height. Depth precision goes with near / distance²,
    // so a fixed 0.5 m near plane left the ground with centimetres of depth resolution from the
    // camera's higher positions, and the roads, kerbs and site surfaces flickered. Nothing in the
    // scene comes within a few percent of the camera's height of the lens, so nothing is clipped.
    camera.near = THREE.MathUtils.clamp(camera.position.y * 0.04, 0.5, 30);
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();

    if (p !== lastP) {
      pieces.update(p);
      site.update(p);
      lastP = p;
    }
    dust.update(p, pieces.dustAt(p));
    // the scan: a light sheet sweeps the mountain; the identification holds the result
    const scanOn = smoothstep(0.535, 0.555, p) * (1 - smoothstep(0.725, 0.75, p));
    const scanX = scanPlaneX(p);
    scanUniforms.uScanOn.value = scanOn;
    scanUniforms.uScanX.value = scanX;
    site.sheet.visible = scanOn > 0.01 && scanX < 29.5;
    site.sheet.position.x = scanX;
    env.scanSheet.opacity = 0.1 * scanOn;
    site.yard.scale.y = Math.max(0.001, smoothstep(0.715, 0.745, p));
    const time = grain.uniforms.uTime;
    if (time) time.value = (p * 97.13) % 10;

    if (composer) composer.render();
    else renderer.render(scene, camera);

    opts.onFrame({
      anchors: anchors.map((a) =>
        project(
          a.track.now.clone().add(lift),
          scanOn > 0.6 && scanX > a.track.now.x + 0.4 && p < 0.725,
        ),
      ),
      zones: ZONES.map((z) => project(z.label, p > 0.845)),
    });
  }

  const schedule = () => {
    if (!raf && !disposed) raf = requestAnimationFrame(frame);
  };

  // compile every program now, so the first scroll does not stutter
  camera.position.set(...cameraAt(0, 16 / 9).pos);
  pieces.update(0);
  await renderer.compileAsync(scene, camera);

  return {
    anchorKinds: anchors.map((a) => [a.cat, a.kind]),
    setProgress(p) {
      progress = clamp01(p);
      schedule();
    },
    setIntro(t) {
      intro = clamp01(t);
      schedule();
    },
    resize(w, h) {
      width = Math.max(1, w);
      height = Math.max(1, h);
      renderer.setSize(width, height, false);
      composer?.setSize(width, height);
      camera.aspect = width / height;
      schedule();
    },
    dispose() {
      disposed = true;
      if (raf) cancelAnimationFrame(raf);
      pieces.meshes.forEach((m) => {
        m.geometry.dispose();
        m.dispose();
      });
      site.dispose();
      dust.dispose();
      city.traverse((o) => {
        if (o instanceof THREE.Mesh) (o.geometry as THREE.BufferGeometry).dispose();
      });
      disposables.forEach((d) => d.dispose());
      composer?.dispose();
      gtao?.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
    },
  };
}
