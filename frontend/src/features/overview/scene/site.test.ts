import { describe, expect, it } from "vitest";

import { MIXER_ROUTE, SITE, TIPPER_ROUTE, shuttle, surfaceAt } from "./site";

/** Half-length and half-width of the trucks (7.8 m × 2.45 m), with a little clearance. */
const HALF_L = 4.2;
const HALF_W = 1.4;

const mixerAt = (p: number) => {
  const z =
    MIXER_ROUTE.from + (MIXER_ROUTE.to - MIXER_ROUTE.from) * shuttle(p * MIXER_ROUTE.cycles);
  return { x0: MIXER_ROUTE.x - HALF_W, x1: MIXER_ROUTE.x + HALF_W, z0: z - HALF_L, z1: z + HALF_L };
};
const tipperAt = (p: number) => {
  const t = shuttle(p * TIPPER_ROUTE.cycles + TIPPER_ROUTE.phase);
  const x = TIPPER_ROUTE.from + (TIPPER_ROUTE.to - TIPPER_ROUTE.from) * t;
  return {
    x0: x - HALF_L,
    x1: x + HALF_L,
    z0: TIPPER_ROUTE.z - HALF_W,
    z1: TIPPER_ROUTE.z + HALF_W,
  };
};

describe("the working vehicles", () => {
  it("shuttle out and back, resting at each end", () => {
    expect(shuttle(0)).toBe(0);
    expect(shuttle(0.5)).toBe(1);
    expect(shuttle(1)).toBe(0);
    expect(shuttle(0.01)).toBeLessThan(0.01); // eases away from rest
  });

  it("stay inside the site, in their lanes, and never meet", () => {
    for (let p = 0; p <= 1; p += 0.002) {
      const a = mixerAt(p);
      const b = tipperAt(p);
      for (const v of [a, b]) {
        expect(v.x0).toBeGreaterThan(SITE.x0);
        expect(v.x1).toBeLessThan(SITE.x1);
        expect(v.z0).toBeGreaterThan(SITE.z0);
        expect(v.z1).toBeLessThan(SITE.z1);
      }
      // the mixer keeps clear of the timber (x ≥ −46.4, z ≥ 21.3) and rebar (x ≤ −52) stacks,
      // and stops short of the concrete pump (z ≤ −33)
      expect(a.z1).toBeLessThan(21.3);
      expect(a.x0).toBeGreaterThan(-52);
      expect(a.z0).toBeGreaterThan(-33);
      // the tipper runs between the mobile crane (z ≤ −37) and the yard's back wall (z ≥ −17),
      // well clear of the tower and its debris
      expect(b.z0).toBeGreaterThan(-37);
      expect(b.z1).toBeLessThan(-17);
      expect(Math.hypot(b.x0, TIPPER_ROUTE.z)).toBeGreaterThan(30);
      // and the two never come near each other
      expect(b.x0 - a.x1).toBeGreaterThan(40);
    }
  });
});

describe("the site's ground", () => {
  it("rises in layers: gravel, then concrete, then the roads", () => {
    expect(surfaceAt(-60, -40)).toBe(0); // open gravel
    expect(surfaceAt(0, 0)).toBeGreaterThan(0); // hardstanding round the tower
    expect(surfaceAt(-10, 80)).toBeGreaterThan(surfaceAt(0, 0)); // the haul road
    expect(surfaceAt(-10, 80)).toBe(surfaceAt(40, 42)); // the roads meet flush
  });

  it("keeps both working routes on bare gravel, so the trucks' wheels meet the ground", () => {
    for (let i = 0; i <= 200; i++) {
      const p = i / 200;
      for (const r of [mixerAt(p), tipperAt(p)])
        for (const x of [r.x0, r.x1]) for (const z of [r.z0, r.z1]) expect(surfaceAt(x, z)).toBe(0);
    }
  });
});
