import { Fragment, useEffect, useRef, useState, type CSSProperties } from "react";
import { Link } from "react-router";

import { BrandMark } from "../../app/BrandMark";
import { Blueprint } from "../../components/cinematic/Blueprint";
import {
  HalftoneWordmarkFooter,
  type FooterColumn,
} from "../../components/ui/HalftoneWordmarkFooter";

import {
  CATEGORIES,
  CHAPTERS,
  chapterIndexAt,
  chapterLocal,
  clamp01,
  pipelineStage,
  smoothstep,
} from "./choreography";
import styles from "./OverviewPage.module.css";
import type { CoreScene, FrameInfo } from "./scene/createScene";
import { useMediaQuery } from "./useMediaQuery";
import { useOutsideWorkspace } from "../../app/appearance";

type Status = "loading" | "ready" | "unsupported";

interface Copy {
  headline: string;
  lede: string;
}

const COPY: Record<(typeof CHAPTERS)[number]["id"], Copy> = {
  arrival: {
    headline: "Every city is a stock of materials.",
    lede: "CORE is a construction-material intelligence platform: it records what buildings are made of, and what becomes of that material when they come down.",
  },
  site: {
    headline: "It starts on a working site.",
    lede: "Sites, projects and buildings are recorded first, so every later photograph, survey and load belongs to a real place and a real structure.",
  },
  building: {
    headline: "A building, surveyed before it comes down.",
    lede: "Pre-demolition surveys record slabs, steel, glazing and timber while they are still in place: what is there, where, and in what condition.",
  },
  demolition: {
    headline: "Then the whole structure is brought down.",
    lede: "Facade first, then the frame. A demolition turns an orderly building into one mixed volume of material, and that is where value is usually lost.",
  },
  debris: {
    headline: "What was a building is now a mountain.",
    lede: "Concrete, steel, timber, glass and fixings, all in one pile. Without a record, it leaves the site as waste.",
  },
  scanning: {
    headline: "The debris is photographed and examined.",
    lede: "Computer vision examines each photograph, outlines the regions it can see and proposes a material for each one.",
  },
  identification: {
    headline: "Proposals, checked by people.",
    lede: "Nothing is final until a reviewer accepts, corrects or rejects it. The model\u2019s proposal and the human decision are kept apart, so either can be traced.",
  },
  recovery: {
    headline: "Recovered by stream, recorded at source.",
    lede: "Reviewed material is separated: concrete for aggregate, steel for reuse, timber stacked, glazing set aside. Each stream keeps its link to the evidence.",
  },
  workspace: {
    headline: "From the building to the record.",
    lede: "Surveys, inspections, incoming loads, reviews and inventory, in one organisation-scoped workspace.",
  },
};

const PIPELINE = ["Photographs captured", "Regions segmented", "Material proposed", "Human review"];
const KIND_LABEL: Record<string, string> = {
  slab: "Slab fragment",
  beam: "I-section beam",
  rubble: "Broken concrete",
  frame: "Facade frame",
  rebar: "Reinforcing bar",
  formwork: "Plywood formwork",
  glass: "Curtain-wall pane",
  column: "Steel column",
};

/** Where each chapter's text sits: 0 bottom-left, 1 top-right, 2 middle-left, 3 bottom-left (CTA). */
const LAYOUT: Record<(typeof CHAPTERS)[number]["id"], number> = {
  arrival: 0,
  site: 1,
  building: 2,
  demolition: 0,
  debris: 0,
  scanning: 2,
  identification: 2,
  recovery: 1,
  workspace: 3,
};

/** The footer's link columns: real destinations only, the rest is plain text. */
function footerColumns(signedIn: boolean, registrationEnabled: boolean): FooterColumn[] {
  return [
    {
      title: "Workspace",
      links: [
        ...(registrationEnabled && !signedIn
          ? [{ label: "Create account", href: "/register" }]
          : []),
        { label: "Open the workspace", href: signedIn ? "/dashboard" : "/" },
        { label: "Sign in", href: "/login" },
      ],
    },
    {
      // the workspace's own sections, opened in the visitor's organisation (see OrgRedirect)
      title: "Platform",
      links: [
        { label: "Surveys and inspections", href: "/?to=projects" },
        { label: "Material review", href: "/?to=inspections" },
        { label: "Recovered inventory", href: "/?to=inventory" },
      ],
    },
  ];
}

/** Scroll length of the pinned journey, in viewport heights. */
const JOURNEY_VH = 1900;

function Words({ text }: { text: string }) {
  const words = text.split(" ");
  return (
    <>
      {words.map((w, i) => (
        <Fragment key={i}>
          <span className={styles.mask}>
            <span
              className={styles.word}
              style={{ "--i": i, "--n": words.length } as CSSProperties}
            >
              {w}
            </span>
          </span>{" "}
        </Fragment>
      ))}
    </>
  );
}

/** The CORE landing page: one continuous, scroll-driven journey through a deconstruction. */
export interface OverviewPageProps {
  signedIn?: boolean;
  registrationEnabled?: boolean;
}

export function OverviewPage({
  signedIn = false,
  registrationEnabled = true,
}: OverviewPageProps = {}) {
  useOutsideWorkspace();
  const reduced = useMediaQuery("(prefers-reduced-motion: reduce)");
  const lite = useMediaQuery("(max-width: 760px), (pointer: coarse)");
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const journeyRef = useRef<HTMLDivElement>(null);
  const blockRefs = useRef<(HTMLElement | null)[]>([]);
  const anchorRefs = useRef<(HTMLDivElement | null)[]>([]);
  const lineRefs = useRef<(SVGLineElement | null)[]>([]);
  const dotRefs = useRef<(SVGCircleElement | null)[]>([]);
  const zoneRefs = useRef<(HTMLDivElement | null)[]>([]);
  const barRef = useRef<HTMLSpanElement>(null);
  const hudRef = useRef<HTMLDivElement>(null);
  const pageRef = useRef<HTMLDivElement>(null);
  /** The smooth scroller, once loaded: programmatic scrolls must go through it. */
  const scrollerRef = useRef<{ scrollTo(y: number, o?: { duration?: number }): void } | null>(null);
  const [status, setStatus] = useState<Status>("loading");
  const [active, setActive] = useState(0);
  const [stage, setStage] = useState(0);
  const [anchorKinds, setAnchorKinds] = useState<[number, string][]>([]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const stageEl = stageRef.current;
    const journey = journeyRef.current;
    const page = pageRef.current;
    if (!canvas || !stageEl || !journey || !page) return;
    let cancelled = false;
    let scene: CoreScene | null = null;
    let observer: ResizeObserver | null = null;
    const cleanups: (() => void)[] = [];

    /** Scroll → timeline progress. The top of the page is the story's first frame. */
    const progressFor = (scrollY: number) => {
      const span = journey.offsetHeight - window.innerHeight;
      return span <= 0 ? 0 : clamp01((scrollY - journey.offsetTop) / span);
    };

    // A reload opens on the first frame again, not wherever the page was left.
    const restoration = history.scrollRestoration;
    history.scrollRestoration = "manual";
    window.scrollTo(0, 0);
    cleanups.push(() => {
      history.scrollRestoration = restoration;
    });

    /** Everything that follows scroll, other than the 3D scene: text, header, HUD. */
    const paint = (p: number) => {
      const index = chapterIndexAt(p);
      setActive(index);
      setStage(pipelineStage(p));
      blockRefs.current.forEach((el, i) => {
        if (!el) return;
        const local = chapterLocal(p, i);
        const isLast = i === CHAPTERS.length - 1;
        const appear = reduced ? (i === index ? 1 : 0) : i === 0 ? 1 : smoothstep(0.02, 0.2, local);
        const leave = reduced ? 0 : isLast ? 0 : smoothstep(0.8, 0.96, local);
        const shown = (i === index || (i === index + 1 && local > 0)) && appear > 0.001;
        el.style.setProperty("--in", String(i === index ? appear : 0));
        el.style.setProperty("--out", String(leave));
        el.dataset.shown = String(shown);
      });
      if (barRef.current) barRef.current.style.transform = `scaleX(${p})`;
      if (hudRef.current) {
        const on = smoothstep(0.535, 0.56, p) * (1 - smoothstep(0.715, 0.735, p));
        hudRef.current.style.opacity = String(on);
      }
    };

    const onFrame = (info: FrameInfo) => {
      // Callouts sit in an ordered column, sorted by their anchors' height, with leader
      // lines back to the pieces: legible at any camera angle, never overlapping.
      const w = window.innerWidth;
      const compact = w < 640;
      const colX = compact ? w - 150 : Math.round(w * 0.6);
      const pitch = compact ? 70 : 78;
      const order = info.anchors
        .map((pt, i) => ({ pt, i }))
        .filter((a) => a.pt.visible)
        .sort((a, b) => a.pt.y - b.pt.y);
      const top = compact ? 190 : 118;
      const slot = new Map(order.map((a, k) => [a.i, k]));
      info.anchors.forEach((pt, i) => {
        const label = anchorRefs.current[i];
        const line = lineRefs.current[i];
        const dot = dotRefs.current[i];
        const k = slot.get(i);
        const visible = pt.visible && k !== undefined;
        const ly = top + (k ?? 0) * pitch;
        if (label) {
          label.style.transform = `translate3d(${colX}px, ${ly}px, 0)`;
          label.dataset.visible = String(visible);
        }
        if (line) {
          line.setAttribute("x1", String(pt.x));
          line.setAttribute("y1", String(pt.y));
          line.setAttribute("x2", String(colX));
          line.setAttribute("y2", String(ly + 14));
          line.dataset.visible = String(visible);
        }
        if (dot) {
          dot.setAttribute("cx", String(pt.x));
          dot.setAttribute("cy", String(pt.y));
          dot.dataset.visible = String(visible);
        }
      });
      const half = compact ? 72 : 112;
      info.zones.forEach((pt, i) => {
        const el = zoneRefs.current[i];
        if (!el) return;
        const x = Math.min(w - half - 8, Math.max(half + 8, pt.x));
        el.style.transform = `translate3d(${x}px, ${pt.y}px, 0)`;
        el.dataset.visible = String(pt.visible);
      });
    };

    // Scrolling, the actions and the text work at once; the 3D scene attaches when it is ready.
    let current = progressFor(window.scrollY);
    // reduced motion: each chapter's still frame instead of the scrubbed timeline
    const shown = (raw: number) => (reduced ? (CHAPTERS[chapterIndexAt(raw)]?.still ?? raw) : raw);
    const update = (scrollY: number) => {
      const raw = progressFor(scrollY);
      current = raw;
      scene?.setProgress(shown(raw));
      paint(raw);
    };
    const onNativeScroll = () => update(window.scrollY);
    window.addEventListener("scroll", onNativeScroll, { passive: true });
    cleanups.push(() => window.removeEventListener("scroll", onNativeScroll));
    update(window.scrollY);

    void (async () => {
      // smooth scrolling (Lenis on GSAP's ticker): small, and not needed for reduced motion
      if (!reduced) {
        try {
          const [{ gsap }, { default: Lenis }] = await Promise.all([
            import("gsap"),
            import("lenis"),
          ]);
          if (cancelled) return;
          const lenis = new Lenis({ lerp: 0.085, smoothWheel: true });
          scrollerRef.current = lenis;
          lenis.on("scroll", ({ scroll }: { scroll: number }) => update(scroll));
          const tick = (time: number) => lenis.raf(time * 1000);
          gsap.ticker.add(tick);
          gsap.ticker.lagSmoothing(0);
          cleanups.push(() => {
            gsap.ticker.remove(tick);
            scrollerRef.current = null;
            lenis.destroy();
          });
        } catch {
          /* native scrolling still works */
        }
      }
      try {
        // Heavy code (Three.js and the scene) loads only on this route.
        const { createScene } = await import("./scene/createScene");
        if (cancelled) return;
        const s = await createScene({
          canvas,
          lite,
          onFrame,
          onProgress: () => undefined,
        });
        if (cancelled) {
          s.dispose();
          return;
        }
        scene = s;
        setAnchorKinds(s.anchorKinds);
        const fit = () => {
          const r = stageEl.getBoundingClientRect();
          s.resize(r.width, r.height);
        };
        fit();
        observer = new ResizeObserver(fit);
        observer.observe(stageEl);
        s.setIntro(1);
        s.setProgress(shown(current));
        setStatus("ready");
      } catch {
        if (!cancelled) setStatus("unsupported");
      }
    })();

    return () => {
      cancelled = true;
      cleanups.forEach((c) => c());
      observer?.disconnect();
      scene?.dispose();
    };
  }, [reduced, lite]);

  /** Scroll to `y`: through the smooth scroller when it runs (it owns the scroll position). */
  const glide = (y: number) => {
    const scroller = scrollerRef.current;
    if (scroller && !reduced) scroller.scrollTo(y, { duration: 1.6 });
    else window.scrollTo({ top: y, behavior: reduced ? "auto" : "smooth" });
  };

  const jump = (i: number) => {
    const journey = journeyRef.current;
    const c = CHAPTERS[i];
    if (!journey || !c) return;
    const span = journey.offsetHeight - window.innerHeight;
    const target = journey.offsetTop + span * (i === 0 ? 0 : c.start + (c.end - c.start) * 0.35);
    glide(target);
  };

  return (
    <div className={styles.page} ref={pageRef}>
      <a href="#after" className={styles.skip}>
        Skip the story
      </a>
      <header className={styles.header}>
        <Link to="/overview" className={styles.brand} aria-label="CORE home">
          <BrandMark size={26} />
          <span>CORE</span>
        </Link>
        <div className={styles.chapterNow} aria-hidden="true">
          <span className={styles.chapterIndex}>{CHAPTERS[active]?.index}</span>
          <span className={styles.chapterTitle}>{CHAPTERS[active]?.title}</span>
          <span className={styles.track}>
            <span ref={barRef} className={styles.trackFill} />
          </span>
        </div>
        <nav className={styles.actions} aria-label="Account">
          {signedIn ? (
            <>
              <Link to="/logout" className={styles.linkQuiet}>
                Sign out
              </Link>
              <Link to="/dashboard" className={styles.linkSolid}>
                Open workspace
              </Link>
            </>
          ) : (
            <>
              <Link to="/login" className={styles.linkQuiet}>
                Sign in
              </Link>
              {registrationEnabled ? (
                <Link to="/register" className={styles.linkSolid}>
                  Create account
                </Link>
              ) : (
                <Link to="/login" className={styles.linkSolid}>
                  Open workspace
                </Link>
              )}
            </>
          )}
        </nav>
      </header>

      <div className={styles.stage} ref={stageRef} data-status={status}>
        <canvas
          ref={canvasRef}
          className={styles.canvas}
          role="img"
          aria-label="Illustrative 3D sequence: the camera comes down from above a city to a construction site, where a tower is demolished into a mountain of debris that is then scanned and separated into recovered materials."
        />
        {status === "unsupported" ? <Blueprint className={styles.poster} /> : null}
        <div className={styles.shade} />
        <svg className={styles.leaders} aria-hidden="true">
          {anchorKinds.map((_, i) => (
            <g key={i}>
              <line
                ref={(n) => {
                  lineRefs.current[i] = n;
                }}
              />
              <circle
                r="4"
                ref={(n) => {
                  dotRefs.current[i] = n;
                }}
              />
            </g>
          ))}
        </svg>
        <div className={styles.labels} aria-hidden="true">
          {anchorKinds.map(([cat, kind], i) => {
            const c = CATEGORIES[cat];
            return (
              <div
                key={i}
                className={styles.annotation}
                style={{ "--tint": c?.colour } as CSSProperties}
                ref={(n) => {
                  anchorRefs.current[i] = n;
                }}
              >
                <span className={styles.region}>
                  Region {String(i + 1).padStart(2, "0")}
                  <b className={styles.material}>{c?.label}</b>
                </span>
                <span className={styles.detail}>{KIND_LABEL[kind] ?? kind}</span>
                <span className={styles.state}>Proposed · awaiting review</span>
              </div>
            );
          })}
          {CATEGORIES.map((c, i) => (
            <div
              key={c.id}
              className={styles.zone}
              style={{ "--tint": c.colour } as CSSProperties}
              ref={(n) => {
                zoneRefs.current[i] = n;
              }}
            >
              <span className={styles.material}>{c.label}</span>
              <span className={styles.detail}>{c.stream}</span>
            </div>
          ))}
        </div>
      </div>

      <div
        className={styles.hud}
        ref={hudRef}
        aria-hidden={
          CHAPTERS[active]?.id !== "scanning" && CHAPTERS[active]?.id !== "identification"
        }
      >
        <p className={styles.hudTitle}>Illustrative demonstration</p>
        <p className={styles.hudNote}>Staged geometry, not model output.</p>
        <ol className={styles.pipeline}>
          {PIPELINE.map((step, i) => (
            <li key={step} data-state={i < stage ? "done" : i === stage ? "active" : "next"}>
              <span>{String(i + 1).padStart(2, "0")}</span>
              {step}
            </li>
          ))}
        </ol>
      </div>

      <ol className={styles.rail} aria-label="Chapters">
        {CHAPTERS.map((c, i) => (
          <li key={c.id} aria-current={active === i ? "step" : undefined}>
            <button type="button" onClick={() => jump(i)}>
              <span className={styles.railIndex}>{c.index}</span>
              <span className={styles.railLabel}>{c.title}</span>
            </button>
          </li>
        ))}
      </ol>

      <main>
        <div className={styles.journey} ref={journeyRef} style={{ height: `${JOURNEY_VH}svh` }}>
          <div className={styles.copyLayer}>
            {CHAPTERS.map((c, i) => (
              <section
                key={c.id}
                className={`${styles.block} ${styles[`block${LAYOUT[c.id]}`] ?? ""}`}
                ref={(n) => {
                  blockRefs.current[i] = n;
                }}
                data-shown={i === 0}
                aria-labelledby={`chapter-${c.id}`}
              >
                <p className={styles.eyebrow}>
                  <span>{c.index}</span> {c.title}
                </p>
                {i === 0 ? (
                  <h1 id={`chapter-${c.id}`} className={styles.headline}>
                    <Words text={COPY[c.id].headline} />
                  </h1>
                ) : (
                  <h2 id={`chapter-${c.id}`} className={styles.headline}>
                    <Words text={COPY[c.id].headline} />
                  </h2>
                )}
                <p className={styles.lede}>{COPY[c.id].lede}</p>
                {c.id === "recovery" ? (
                  <ul className={styles.keyMobile} aria-label="Recovery streams">
                    {CATEGORIES.map((k) => (
                      <li key={k.id} style={{ "--tint": k.colour } as CSSProperties}>
                        <b>{k.label}</b> {k.stream}
                      </li>
                    ))}
                  </ul>
                ) : null}
                {c.id === "workspace" ? (
                  <div className={styles.ctaRow}>
                    {signedIn ? (
                      <Link to="/dashboard" className={styles.linkSolid}>
                        Open the workspace
                      </Link>
                    ) : registrationEnabled ? (
                      <>
                        <Link to="/register" className={styles.linkSolid}>
                          Create account
                        </Link>
                        <Link to="/login" className={styles.linkQuiet}>
                          Sign in
                        </Link>
                        <Link to="/" className={styles.linkQuiet}>
                          Open the workspace
                        </Link>
                      </>
                    ) : (
                      <Link to="/" className={styles.linkSolid}>
                        Open the workspace
                      </Link>
                    )}
                    <a href="#after" className={styles.linkQuiet}>
                      How CORE works
                    </a>
                  </div>
                ) : null}
              </section>
            ))}
          </div>
        </div>

        <div id="after" className={styles.after}>
          <HalftoneWordmarkFooter
            wordmark="CORE"
            label="CORE"
            meta="Construction Material Intelligence and Recovery."
            columns={footerColumns(signedIn, registrationEnabled)}
            palette={{ background: "#0e1012", ink: "#f2efe8", warm: "#d99a2b" }}
            monoFamily='"CORE Mono", ui-monospace, "SF Mono", Menlo, monospace'
            fit={0.94}
            crop={0.1}
            height="clamp(500px, 44vw, 600px)"
          />
        </div>
      </main>
    </div>
  );
}
