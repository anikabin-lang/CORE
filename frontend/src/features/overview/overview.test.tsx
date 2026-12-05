import { render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  CATEGORIES,
  CHAPTERS,
  PHASE,
  cameraAt,
  chapterIndexAt,
  chapterLocal,
  fovAt,
  pieceT,
  pipelineStage,
  scanPlaneX,
  scanProgress,
} from "./choreography";

const created = vi.hoisted(() => ({ fail: false, scene: null as null | Record<string, unknown> }));
vi.mock("./scene/createScene", () => ({
  createScene: () => {
    if (created.fail) return Promise.reject(new Error("WebGL is not available"));
    created.scene = {
      anchorKinds: [],
      setProgress: vi.fn(),
      setIntro: vi.fn(),
      resize: vi.fn(),
      dispose: vi.fn(),
    };
    return Promise.resolve(created.scene);
  },
}));
vi.mock("lenis", () => ({
  default: class {
    on() {}
    raf() {}
    scrollTo() {}
    destroy() {}
  },
}));

import { OverviewPage } from "./OverviewPage";

describe("choreography", () => {
  it("chapters tile the whole timeline in order", () => {
    expect(CHAPTERS[0]?.start).toBe(0);
    expect(CHAPTERS.at(-1)?.end).toBe(1);
    CHAPTERS.slice(1).forEach((c, i) => expect(c.start).toBe(CHAPTERS[i]?.end));
    CHAPTERS.forEach((c, i) => expect(c.index).toBe(String(i + 1).padStart(2, "0")));
    expect(chapterIndexAt(0)).toBe(0);
    expect(chapterIndexAt(0.3)).toBe(3);
    expect(chapterIndexAt(0.6)).toBe(5);
    expect(chapterIndexAt(1)).toBe(CHAPTERS.length - 1);
    expect(chapterLocal(0.05, 0)).toBeCloseTo(0.5);
  });

  it("orders the phases: facade, collapse, scan, sort", () => {
    expect(PHASE.facade[0]).toBeLessThan(PHASE.collapse[0]);
    expect(PHASE.collapse[1]).toBeLessThanOrEqual(PHASE.scan[0]);
    expect(PHASE.scan[1]).toBeLessThanOrEqual(PHASE.sort[0]);
    expect(pipelineStage(PHASE.scan[0] - 0.01)).toBe(0);
    expect(pipelineStage(1)).toBe(3);
  });

  it("moves the camera continuously and keeps it above the ground", () => {
    let prev = cameraAt(0, 1.6).pos;
    for (let p = 0.005; p <= 1; p += 0.005) {
      const { pos } = cameraAt(p, 1.6);
      expect(pos[1]).toBeGreaterThan(2);
      // continuous: no jumps (the aerial descent covers the most ground per step)
      expect(Math.hypot(pos[0] - prev[0], pos[1] - prev[1], pos[2] - prev[2])).toBeLessThan(30);
      prev = pos;
    }
  });

  it("staggers pieces inside a phase and sweeps the scan once", () => {
    const [a, b] = PHASE.sort;
    expect(pieceT(a, PHASE.sort, 0, 0.05)).toBe(0);
    expect(pieceT(b, PHASE.sort, 1, 0.05)).toBe(1);
    expect(scanProgress(PHASE.scan[0])).toBe(0);
    expect(scanProgress(PHASE.scan[1])).toBe(1);
    expect(scanPlaneX(0)).toBeLessThan(scanPlaneX(1));
  });
});

type V = [number, number, number];
const vsub = (a: V, b: V): V => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const vnorm = (a: V): V => {
  const l = Math.hypot(...a);
  return [a[0] / l, a[1] / l, a[2] / l];
};
const vcross = (a: V, b: V): V => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];

/**
 * How far away the ground is along the frame's highest rays (top edge and top corners), in
 * metres; Infinity when any of them is level with or above the horizon. Ignores the portrait
 * view offset, which only lowers the top edge, so this is the conservative case.
 */
function farthestGround(pos: V, target: V, fovDeg: number, aspect: number): number {
  const f = vnorm(vsub(target, pos));
  const r = vnorm(vcross(f, [0, 1, 0]));
  const u = vcross(r, f);
  const tv = Math.tan((fovDeg * Math.PI) / 360);
  const th = tv * aspect;
  let worst = 0;
  for (const side of [-1, 0, 1]) {
    const d: V = [0, 1, 2].map(
      (n) => (f[n] ?? 0) + (u[n] ?? 0) * tv + (r[n] ?? 0) * th * side,
    ) as V;
    if (d[1] >= 0) return Infinity;
    worst = Math.max(worst, (pos[1] * Math.hypot(d[0], d[2])) / -d[1]);
  }
  return worst;
}

describe("the first frame: the city from the air", () => {
  it("never looks past the end of the world while the air is clear", () => {
    // there is no haze over the first frames, so nothing would hide the world's edge: the
    // frame's highest rays must meet the ground well inside it (far plane 2600 m; ground ±3240 m)
    for (const aspect of [1.78, 1.6, 1.33, 0.46]) {
      for (let p = 0; p <= 0.02; p += 0.002) {
        const { pos, target } = cameraAt(p, aspect);
        expect(farthestGround(pos, target, fovAt(p, aspect), aspect)).toBeLessThan(2200);
      }
    }
  });
});

describe("OverviewPage", () => {
  beforeEach(() => {
    created.fail = false;
    created.scene = null;
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: false,
      media: query,
      addEventListener() {},
      removeEventListener() {},
    }));
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        disconnect() {}
        unobserve() {}
      },
    );
  });
  afterEach(() => vi.unstubAllGlobals());

  const renderPage = () =>
    render(
      <MemoryRouter>
        <OverviewPage />
      </MemoryRouter>,
    );

  it("tells the whole story in text, with a way into the workspace", () => {
    renderPage();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Every city is a stock of materials.",
    );
    expect(screen.getAllByRole("heading", { level: 2 }).length).toBeGreaterThanOrEqual(4);
    for (const link of screen.getAllByRole("link", { name: /Open (the )?workspace/ }))
      expect(link).toHaveAttribute("href", "/");
    expect(screen.getAllByRole("link", { name: "Sign in" })[0]).toHaveAttribute("href", "/login");
  });

  it("goes from the journey straight into the footer, which carries the way in", () => {
    renderPage();
    // the separate "In the workspace" section and its four steps are gone
    expect(screen.queryByText(/In the workspace/)).not.toBeInTheDocument();
    for (const step of ["Survey", "Inspect", "Review", "Record"])
      expect(screen.queryByRole("heading", { name: step })).not.toBeInTheDocument();
    const footer = screen.getByRole("contentinfo");
    expect(footer.closest("#after")).not.toBeNull(); // "Skip the story" lands on it
    const href = (name: string) => within(footer).getByRole("link", { name }).getAttribute("href");
    expect(href("Open the workspace")).toBe("/");
    expect(href("Sign in")).toBe("/login");
    expect(href("Surveys and inspections")).toBe("/?to=projects");
    expect(href("Material review")).toBe("/?to=inspections");
    expect(href("Recovered inventory")).toBe("/?to=inventory");
  });

  it("opens on the story's first frame: the arrival, over the city", () => {
    const { container } = renderPage();
    // the arrival is the first chapter, shown from the start, and the page's heading
    const first = container.querySelector("main section");
    expect(first).toHaveAttribute("aria-labelledby", "chapter-arrival");
    expect(first).toHaveAttribute("data-shown", "true");
    expect(screen.getByRole("heading", { level: 1 }).id).toBe("chapter-arrival");
    // nothing comes before it: no hero, no specimen, no loader, no opening to scroll through
    expect(container.firstElementChild).not.toHaveAttribute("data-opening");
    expect(screen.queryByRole("region", { name: "CORE" })).not.toBeInTheDocument();
    expect(screen.queryByText(/Specimen/)).not.toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    const rail = screen.getByRole("list", { name: "Chapters" });
    expect(within(rail).getAllByRole("button")[0]).toHaveTextContent("01Arrival");
    // the header keeps both ways in
    const header = screen.getByRole("navigation", { name: "Account" });
    expect(within(header).getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login");
    expect(within(header).getByRole("link", { name: "Create account" })).toHaveAttribute(
      "href",
      "/register",
    );
  });

  it("returns to the first frame on reload, and draws it first", async () => {
    const scrollTo = vi.fn();
    vi.stubGlobal("scrollTo", scrollTo);
    history.scrollRestoration = "auto";
    const view = renderPage();
    expect(history.scrollRestoration).toBe("manual");
    expect(scrollTo).toHaveBeenCalledWith(0, 0);
    await waitFor(() => expect(created.scene).not.toBeNull());
    const scene = created.scene as { setProgress: ReturnType<typeof vi.fn> };
    await waitFor(() => expect(scene.setProgress).toHaveBeenCalledWith(0));
    view.unmount();
    expect(history.scrollRestoration).toBe("auto");
  });

  it("labels the scan as an illustration and never shows invented figures", () => {
    renderPage();
    expect(screen.getByText("Illustrative demonstration")).toBeInTheDocument();
    expect(screen.getByText(/not model output/)).toBeInTheDocument();
    expect(screen.queryByText(/%|confidence|accuracy/i)).not.toBeInTheDocument();
    for (const c of CATEGORIES) expect(screen.getAllByText(c.label).length).toBeGreaterThan(0);
  });

  it("falls back to text when WebGL is unavailable", async () => {
    created.fail = true;
    const { container } = renderPage();
    await waitFor(() =>
      expect(
        container.querySelector('canvas[aria-label^="Illustrative 3D"]')?.parentElement,
      ).toHaveAttribute("data-status", "unsupported"),
    );
    expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
  });

  it("starts the scene on mount and disposes it on unmount", async () => {
    const view = renderPage();
    await waitFor(() => expect(created.scene).not.toBeNull());
    const scene = created.scene as {
      setProgress: ReturnType<typeof vi.fn>;
      dispose: ReturnType<typeof vi.fn>;
    };
    await waitFor(() => expect(scene.setProgress).toHaveBeenCalled());
    view.unmount();
    expect(scene.dispose).toHaveBeenCalled();
  });
});
