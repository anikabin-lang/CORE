/**
 * Collapse dust: a few dozen large, soft billboards (not a particle storm). They rise from
 * the base as the structure fails, billow outward, then thin and drift downwind while the
 * pile settles. Driven by progress, so they scrub both ways like everything else.
 */

import * as THREE from "three";

import { PHASE, clamp01, phaseT, smoothstep } from "../choreography";

import { rng } from "./building";

function puffTexture(): THREE.CanvasTexture {
  const size = 128;
  const el = document.createElement("canvas");
  el.width = el.height = size;
  const c = el.getContext("2d");
  if (c) {
    const r = rng(9);
    for (let i = 0; i < 26; i++) {
      const x = size / 2 + (r() - 0.5) * size * 0.45;
      const y = size / 2 + (r() - 0.5) * size * 0.45;
      const rad = size * (0.18 + r() * 0.22);
      const g = c.createRadialGradient(x, y, 0, x, y, rad);
      g.addColorStop(0, "rgba(255,255,255,0.16)");
      g.addColorStop(1, "rgba(255,255,255,0)");
      c.fillStyle = g;
      c.fillRect(0, 0, size, size);
    }
  }
  const t = new THREE.CanvasTexture(el);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

interface Puff {
  sprite: THREE.Sprite;
  base: THREE.Vector3;
  out: THREE.Vector3;
  start: number;
  size: number;
}

export class Dust {
  readonly group = new THREE.Group();
  private readonly puffs: Puff[] = [];
  private readonly texture = puffTexture();
  private readonly materials: THREE.SpriteMaterial[] = [];

  constructor(lite: boolean) {
    const r = rng(17);
    const n = lite ? 18 : 42;
    for (let i = 0; i < n; i++) {
      const material = new THREE.SpriteMaterial({
        map: this.texture,
        color: new THREE.Color().setHSL(0.08, 0.16, 0.5 + r() * 0.1),
        transparent: true,
        depthWrite: false,
        opacity: 0,
      });
      this.materials.push(material);
      const sprite = new THREE.Sprite(material);
      const a = r() * Math.PI * 2;
      const base = new THREE.Vector3(
        Math.cos(a) * (6 + r() * 10),
        2 + r() * 6,
        Math.sin(a) * (5 + r() * 8),
      );
      const out = new THREE.Vector3(Math.cos(a), 0, Math.sin(a)).multiplyScalar(14 + r() * 18);
      out.y = 6 + r() * 16;
      sprite.renderOrder = 4;
      this.group.add(sprite);
      this.puffs.push({ sprite, base, out, start: r() * 0.35, size: 14 + r() * 18 });
    }
  }

  /** `strength` (0 → 1) from the scene's dust curve. */
  update(p: number, strength: number) {
    const t = phaseT(p, PHASE.dust);
    this.group.visible = strength > 0.002;
    if (!this.group.visible) return;
    const drift = smoothstep(0.35, 1, t);
    for (const puff of this.puffs) {
      const life = clamp01((t - puff.start) / 0.5);
      const grow = 1 - Math.pow(1 - life, 2);
      puff.sprite.position.set(
        puff.base.x + puff.out.x * grow + drift * 22,
        puff.base.y + puff.out.y * grow,
        puff.base.z + puff.out.z * grow + drift * 6,
      );
      const s = puff.size * (0.4 + grow * 1.1);
      puff.sprite.scale.set(s, s * 0.82, 1);
      const material = puff.sprite.material;
      material.opacity = strength * smoothstep(0, 0.2, life) * (0.5 - drift * 0.32);
      material.rotation = puff.start * 6 + grow * 0.4;
    }
  }

  dispose() {
    this.texture.dispose();
    this.materials.forEach((m) => m.dispose());
  }
}
