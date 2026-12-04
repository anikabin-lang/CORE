// Halftone Wordmark Footer: a site footer whose wordmark is set enormous and cropped by the
// bottom edge, printed as a field of halftone dots. Each dot is sized by how much of the
// letter covers its cell, so the type keeps its edges at any scale. Move across it and the
// dots part around the pointer on springs, warming in colour as they are pushed off their
// place; click and a shock ring runs through the word. Above it sit a brand line, link
// columns and a back-to-top, separated by a hairline, over a fine print grain.
//
// Adapted from a 21st.dev component: CSS Modules instead of an inlined <style>, strict
// TypeScript, router links for in-app paths, and plain text for items without a link.
// A 2D canvas draws the dots; it sleeps when nothing moves and when off screen.

import { useEffect, useRef, type CSSProperties } from "react";
import { Link } from "react-router";

import styles from "./HalftoneWordmarkFooter.module.css";

export interface HalftonePalette {
  /** The footer background. */
  background: string;
  /** The dots at rest, and the text. */
  ink: string;
  /** The colour a dot warms toward as it is pushed off its place. */
  warm: string;
}

export interface FooterLink {
  label: string;
  /** In-app paths ("/…") use the router; other URLs open as links; none renders text. */
  href?: string;
}

export interface FooterColumn {
  title: string;
  links: FooterLink[];
}

export interface HalftoneWordmarkFooterProps {
  /** The giant word printed in dots. */
  wordmark: string;
  /** Top-left brand line. */
  label: string;
  /** The muted line under it. */
  meta?: string;
  /** Link columns along the top. */
  columns?: FooterColumn[];
  /** Show the back-to-top button. Defaults to true. */
  backToTop?: boolean;
  palette: HalftonePalette;
  /** Distance between dot centres, in CSS px. Defaults to 6. */
  dotGap?: number;
  /** How far the pointer pushes, in CSS px. Defaults to 80. */
  radius?: number;
  /** The word's width as a share of the footer's. Above 1 crops its sides. Defaults to 1.02. */
  fit?: number;
  /** How much of the word's cap height hangs below the bottom edge, 0–0.6. Defaults to 0.2. */
  crop?: number;
  /** Print grain over everything, 0–1. Defaults to 0.5. */
  grain?: number;
  /** Pointer and click response. Defaults to true. */
  interactive?: boolean;
  /** Face for the wordmark (a canvas font stack, not a CSS variable). */
  fontFamily?: string;
  /** Weight of the wordmark. Defaults to 800. */
  fontWeight?: number;
  /** Face for the small type. */
  monoFamily?: string;
  /** Root height: a definite length, never a percentage. */
  height?: string;
  className?: string;
}

const SANS_STACK =
  '"Inter var", "Inter", "Helvetica Neue", Arial, system-ui, -apple-system, sans-serif';
const MONO_STACK = '"JetBrains Mono", "SF Mono", ui-monospace, Menlo, Consolas, monospace';

/* ------------------------------------------------------------------------------------------ */
/* Pure helpers (unit-tested)                                                                  */
/* ------------------------------------------------------------------------------------------ */

/** Hex → [r, g, b] in 0–255, or null for anything that isn't #rgb / #rrggbb. */
export function hwfHex(hex: string): [number, number, number] | null {
  const m = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(hex.trim());
  const body = m?.[1];
  if (!body) return null;
  const h =
    body.length === 3
      ? body
          .split("")
          .map((c) => c + c)
          .join("")
      : body;
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
}

/** Dot radius for a cell coverage in [0, 1]: area-true, so tone stays even. */
export function hwfRadius(coverage: number, gap: number): number {
  const c = Math.min(1, Math.max(0, coverage));
  return Math.sqrt(c) * gap * 0.56;
}

/**
 * One step of a dot's spring back to home, plus the push from a pointer at (px, py) within
 * radius r. Returns [x, y, vx, vy]. Away from the pointer a displaced dot heads home and rests.
 */
export function hwfStep(
  x: number,
  y: number,
  vx: number,
  vy: number,
  hx: number,
  hy: number,
  px: number,
  py: number,
  r: number,
): [number, number, number, number] {
  const dx = x - px;
  const dy = y - py;
  const d2 = dx * dx + dy * dy;
  if (r > 0 && d2 < r * r) {
    const d = Math.sqrt(d2) + 0.001;
    const f = (1 - d / r) * 2.6;
    vx += (dx / d) * f;
    vy += (dy / d) * f;
  }
  vx = (vx + (hx - x) * 0.05) * 0.84;
  vy = (vy + (hy - y) * 0.05) * 0.84;
  return [x + vx, y + vy, vx, vy];
}

/** How warm a dot is drawn: 0 at home, 1 once it is `span` px or more away. */
export function hwfWarmth(x: number, y: number, hx: number, hy: number, span: number): number {
  const d = Math.hypot(x - hx, y - hy);
  return span > 0 ? Math.min(1, d / span) : 0;
}

/** Font size that sets `measured` (width at 100px) to fill `width` exactly. */
export function hwfFitSize(measured: number, width: number): number {
  return measured > 0 ? (width / measured) * 100 : 0;
}

/* ------------------------------------------------------------------------------------------ */

function FooterItem({ link }: { link: FooterLink }) {
  const { href, label } = link;
  if (!href) return <span className={styles.text}>{label}</span>;
  if (href.startsWith("/"))
    return (
      <Link to={href} className={styles.link}>
        {label}
      </Link>
    );
  return (
    <a href={href} className={styles.link} target="_blank" rel="noreferrer">
      {label}
    </a>
  );
}

export function HalftoneWordmarkFooter({
  wordmark,
  label,
  meta,
  columns = [],
  backToTop = true,
  palette,
  dotGap = 6,
  radius = 80,
  fit = 1.02,
  crop = 0.2,
  grain = 0.5,
  interactive = true,
  fontFamily = SANS_STACK,
  fontWeight = 800,
  monoFamily = MONO_STACK,
  height = "560px",
  className = "",
}: HalftoneWordmarkFooterProps) {
  const rootRef = useRef<HTMLElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const opts = useRef({ palette, radius, crop, grain, interactive, fontFamily, fontWeight });
  useEffect(() => {
    opts.current = { palette, radius, crop, grain, interactive, fontFamily, fontWeight };
  });
  const key = [
    wordmark,
    dotGap,
    fit,
    crop,
    grain,
    fontFamily,
    fontWeight,
    palette.background,
    palette.ink,
    palette.warm,
  ].join("|");

  useEffect(() => {
    const root = rootRef.current;
    const canvas = canvasRef.current;
    if (!root || !canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let w = 0;
    let h = 0;
    let dpr = 1;
    let px = -1e5;
    let py = -1e5;
    let raf = 0;
    let visible = true;
    let awake = true;
    let ring = { x: 0, y: 0, t: -1 };
    // flat array: x, y, vx, vy, hx, hy, r per dot
    let dots = new Float32Array(0);
    let count = 0;
    let grainTile: HTMLCanvasElement | null = null;
    const ink = hwfHex(opts.current.palette.ink) ?? [233, 228, 218];
    const warm = hwfHex(opts.current.palette.warm) ?? [233, 118, 43];

    const layout = () => {
      const o = opts.current;
      const rect = root.getBoundingClientRect();
      w = Math.max(1, Math.round(rect.width));
      h = Math.max(1, Math.round(rect.height));
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);

      // set the word once, at a size that fills the width, on a 1× mask
      const mask = document.createElement("canvas");
      mask.width = w;
      mask.height = h;
      const m = mask.getContext("2d", { willReadFrequently: true });
      if (!m) return;
      m.font = `${o.fontWeight} 100px ${o.fontFamily}`;
      const word = wordmark || " ";
      const size = hwfFitSize(m.measureText(word).width, w * fit);
      m.font = `${o.fontWeight} ${size}px ${o.fontFamily}`;
      const box = m.measureText(word);
      const cap = box.actualBoundingBoxAscent || size * 0.72;
      const c = Math.max(0, Math.min(0.6, o.crop));
      m.fillStyle = "#000";
      m.textBaseline = "alphabetic";
      m.fillText(word, (w - box.width) / 2, h + cap * c);
      const img = m.getImageData(0, 0, w, h).data;

      const gap = Math.max(3, dotGap);
      const cols = Math.ceil(w / gap);
      const rows = Math.ceil(h / gap);
      const tmp: number[] = [];
      for (let gy = 0; gy < rows; gy++) {
        for (let gx = 0; gx < cols; gx++) {
          // coverage: average alpha over a 3 × 3 sample of the cell
          let sum = 0;
          for (let sy = 0; sy < 3; sy++) {
            for (let sx = 0; sx < 3; sx++) {
              const x = Math.min(w - 1, Math.floor(gx * gap + ((sx + 0.5) * gap) / 3));
              const y = Math.min(h - 1, Math.floor(gy * gap + ((sy + 0.5) * gap) / 3));
              sum += img[(y * w + x) * 4 + 3] ?? 0;
            }
          }
          const cov = sum / (9 * 255);
          if (cov < 0.06) continue;
          const hx = gx * gap + gap / 2;
          const hy = gy * gap + gap / 2;
          tmp.push(hx, hy, 0, 0, hx, hy, hwfRadius(cov, gap));
        }
      }
      dots = new Float32Array(tmp);
      count = tmp.length / 7;

      // a fixed tile of print grain, drawn once and laid over every frame
      grainTile = document.createElement("canvas");
      grainTile.width = 256;
      grainTile.height = 256;
      const g = grainTile.getContext("2d");
      if (g) {
        const id = g.createImageData(256, 256);
        for (let i = 0; i < id.data.length; i += 4) {
          const v = Math.random() * 255;
          id.data[i] = id.data[i + 1] = id.data[i + 2] = v;
          id.data[i + 3] = Math.random() < 0.5 ? 0 : 255;
        }
        g.putImageData(id, 0, 0);
      }
      awake = true;
    };

    const draw = (now: number) => {
      const o = opts.current;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.fillStyle = o.palette.background;
      ctx.fillRect(0, 0, w, h);

      const r = o.interactive && !reduced ? Math.max(0, o.radius) : 0;
      const ringAge = ring.t < 0 ? 1e9 : now - ring.t;
      const ringR = ringAge * 0.9;
      let moving = false;
      for (let i = 0; i < count; i++) {
        const j = i * 7;
        let x = dots[j] ?? 0;
        let y = dots[j + 1] ?? 0;
        let vx = dots[j + 2] ?? 0;
        let vy = dots[j + 3] ?? 0;
        const hx = dots[j + 4] ?? 0;
        const hy = dots[j + 5] ?? 0;
        if (!reduced) {
          if (ringAge < 900) {
            const dx = hx - ring.x;
            const dy = hy - ring.y;
            const d = Math.sqrt(dx * dx + dy * dy) + 0.001;
            const band = 1 - Math.min(1, Math.abs(d - ringR) / 26);
            if (band > 0) {
              const f = band * 3.2 * (1 - ringAge / 900);
              vx += (dx / d) * f;
              vy += (dy / d) * f;
            }
          }
          [x, y, vx, vy] = hwfStep(x, y, vx, vy, hx, hy, px, py, r);
          if (Math.abs(vx) + Math.abs(vy) > 0.02 || Math.abs(x - hx) + Math.abs(y - hy) > 0.05)
            moving = true;
          else {
            x = hx;
            y = hy;
            vx = 0;
            vy = 0;
          }
          dots[j] = x;
          dots[j + 1] = y;
          dots[j + 2] = vx;
          dots[j + 3] = vy;
        }
        const k = hwfWarmth(x, y, hx, hy, 28);
        ctx.fillStyle =
          k > 0.02
            ? `rgb(${Math.round(ink[0] + (warm[0] - ink[0]) * k)},${Math.round(
                ink[1] + (warm[1] - ink[1]) * k,
              )},${Math.round(ink[2] + (warm[2] - ink[2]) * k)})`
            : o.palette.ink;
        ctx.beginPath();
        ctx.arc(x, y, dots[j + 6] ?? 0, 0, Math.PI * 2);
        ctx.fill();
      }

      if (grainTile && o.grain > 0) {
        ctx.globalAlpha = Math.min(1, o.grain) * 0.09;
        ctx.globalCompositeOperation = "overlay";
        const pattern = ctx.createPattern(grainTile, "repeat");
        if (pattern) {
          ctx.fillStyle = pattern;
          ctx.fillRect(0, 0, w, h);
        }
        ctx.globalAlpha = 1;
        ctx.globalCompositeOperation = "source-over";
      }
      // sleep once everything is home and nothing is pushing
      awake = moving || ringAge < 900 || px > -1e4;
    };

    const loop = (now: number) => {
      raf = 0;
      if (!visible) return;
      draw(now);
      if (awake) raf = requestAnimationFrame(loop);
    };
    const wake = () => {
      awake = true;
      if (!raf && visible) raf = requestAnimationFrame(loop);
    };

    const toLocal = (e: PointerEvent): [number, number] => {
      const b = canvas.getBoundingClientRect();
      return [e.clientX - b.left, e.clientY - b.top];
    };
    const onMove = (e: PointerEvent) => {
      if (!opts.current.interactive) return;
      [px, py] = toLocal(e);
      wake();
    };
    const onLeave = () => {
      px = -1e5;
      py = -1e5;
      wake();
    };
    const onDown = (e: PointerEvent) => {
      if (!opts.current.interactive || reduced) return;
      if (e.target instanceof Element && e.target.closest("a,button")) return;
      const [x, y] = toLocal(e);
      ring = { x, y, t: performance.now() };
      wake();
    };

    layout();
    draw(performance.now());
    wake();

    root.addEventListener("pointermove", onMove);
    root.addEventListener("pointerleave", onLeave);
    root.addEventListener("pointerdown", onDown);
    const ro = new ResizeObserver(() => {
      layout();
      wake();
    });
    ro.observe(root);
    const io = new IntersectionObserver((entries) => {
      visible = entries[0] ? entries[0].isIntersecting : true;
      if (visible) wake();
    });
    io.observe(root);
    // a web font that lands late re-sets the word in its real face
    let alive = true;
    void document.fonts.ready.then(() => {
      if (!alive) return;
      layout();
      wake();
    });

    return () => {
      alive = false;
      cancelAnimationFrame(raf);
      ro.disconnect();
      io.disconnect();
      root.removeEventListener("pointermove", onMove);
      root.removeEventListener("pointerleave", onLeave);
      root.removeEventListener("pointerdown", onDown);
    };
    // `key` covers every input that changes the layout; the rest is read from `opts`
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return (
    <footer
      ref={rootRef}
      className={`${styles.root} ${className}`}
      style={
        {
          height,
          "--hwf-bg": palette.background,
          "--hwf-ink": palette.ink,
          "--hwf-mono": monoFamily,
        } as CSSProperties
      }
    >
      <canvas ref={canvasRef} className={styles.canvas} aria-hidden="true" />
      <span className={styles.sr}>{wordmark}</span>
      <div className={styles.top}>
        <div className={styles.brand}>
          <strong>{label}</strong>
          {meta ? <span>{meta}</span> : null}
        </div>
        {columns.map((col) => (
          <nav className={styles.col} key={col.title} aria-label={col.title}>
            <h3>{col.title}</h3>
            <ul>
              {col.links.map((l) => (
                <li key={l.label}>
                  <FooterItem link={l} />
                </li>
              ))}
            </ul>
          </nav>
        ))}
      </div>
      <div className={styles.rule}>
        {backToTop ? (
          <button
            type="button"
            className={styles.link}
            onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
          >
            Back to top ↑
          </button>
        ) : null}
      </div>
    </footer>
  );
}
