import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { ChevronDown } from "lucide-react";

import { useI18n } from "../i18n/I18nProvider";

import styles from "./PillTabs.module.css";

export interface Tab {
  id: string;
  to: string;
  label: string;
  title?: string;
  /** The page itself (aria-current), or a page that belongs to the tab. */
  state: "page" | "related" | null;
}

/** Primary tabs stay visible; secondary records move into More on desktop screens (CSS decides when). */
const FOLD = 3;

interface Measure {
  left: number;
  top: number;
  width: number;
  height: number;
  boxWidth: number;
  boxHeight: number;
}

/** The element the pill sits under: the current tab, or the More button when it is folded away. */
function tabElement(box: HTMLElement, id: string | null, more: HTMLElement | null) {
  const el = id ? box.querySelector<HTMLElement>(`[data-tab="${CSS.escape(id)}"]`) : null;
  return el && !el.offsetWidth ? more : el;
}

function measure(box: HTMLElement, el: HTMLElement): Measure | null {
  if (!el.offsetWidth) return null;
  return {
    left: el.offsetLeft,
    top: el.offsetTop,
    width: el.offsetWidth,
    height: el.offsetHeight,
    boxWidth: box.scrollWidth,
    boxHeight: box.offsetHeight,
  };
}

/** Where the pill goes and how it travels: it stretches toward the direction it moves. */
function applyPill(p: HTMLElement, m: Measure, previousLeft: number | null, animated: boolean) {
  const moving = animated && previousLeft !== null;
  const right = previousLeft !== null && m.left > previousLeft;
  const [lead, trail] = right ? ["0.55s", "0.36s"] : ["0.36s", "0.55s"];
  p.style.setProperty("--dl", moving ? lead : "0s");
  p.style.setProperty("--dr", moving ? trail : "0s");
  p.style.setProperty("--el", right ? "var(--in-out)" : "var(--calm)");
  p.style.setProperty("--er", right ? "var(--calm)" : "var(--in-out)");
  p.style.setProperty("--l", `${m.left}px`);
  p.style.setProperty("--r", `${m.boxWidth - (m.left + m.width)}px`);
  p.style.setProperty("--t", `${m.top}px`);
  p.style.setProperty("--b", `${m.boxHeight - (m.top + m.height)}px`);
  p.style.opacity = "1";
}

/** When the tab strip scrolls sideways, keep the current tab in the middle. */
function centreInScroller(scroller: HTMLElement | null, m: Measure, animated: boolean) {
  if (!scroller || scroller.scrollWidth <= scroller.clientWidth) return;
  const left = Math.max(0, m.left - (scroller.clientWidth - m.width) / 2);
  scroller.scrollTo({ left, behavior: animated ? "smooth" : "auto" });
}

/**
 * Corbel's ink tabs: one dark pill sits behind the current tab and, on a move, its two edges
 * travel on their own (the leading edge first), so it stretches toward the new tab instead of
 * sliding. A second, ink-coloured row of the same labels is clipped to the pill, so each label
 * turns light exactly where the pill's edge passes it.
 */
export function PillTabs({ label, tabs }: { label: string; tabs: Tab[] }) {
  const { t } = useI18n();
  const track = useRef<HTMLDivElement>(null);
  const pill = useRef<HTMLSpanElement>(null);
  const moreRef = useRef<HTMLButtonElement>(null);
  const last = useRef<number | null>(null);
  const [more, setMore] = useState(false);
  const extra = tabs.slice(FOLD);
  const current = tabs.findIndex((t) => t.state !== null);
  const currentId = current >= 0 ? tabs[current]!.id : null;

  useLayoutEffect(() => {
    const box = track.current;
    const p = pill.current;
    if (!box || !p) return;
    let rafId = 0;

    const place = (animated: boolean) => {
      // Layout reads first, then style writes, so the browser reflows once.
      const el = tabElement(box, currentId, moreRef.current);
      const m = el ? measure(box, el) : null;
      if (!m) {
        p.style.opacity = "0";
        last.current = null;
        return;
      }
      applyPill(p, m, last.current, animated);
      last.current = m.left;
      centreInScroller(box.parentElement, m, animated);
    };

    place(true);
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(rafId);
      rafId = requestAnimationFrame(() => place(false));
    });
    ro.observe(box);
    return () => {
      cancelAnimationFrame(rafId);
      ro.disconnect();
    };
  }, [currentId, tabs.length]);

  useEffect(() => {
    if (!more) return;
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent) {
        if (e.key !== "Escape") return;
        setMore(false);
        moreRef.current?.focus();
        return;
      }
      const t = e.target as Node;
      if (!moreRef.current?.parentElement?.contains(t)) setMore(false);
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", close);
    };
  }, [more]);

  const folded = current >= FOLD;
  const row = (copy: boolean) => (
    <>
      {tabs.map((t, i) =>
        copy ? (
          <span key={t.id} className={`${styles.tab} ${i >= FOLD ? styles.extra : ""}`}>
            {t.label}
          </span>
        ) : (
          <Link
            key={t.id}
            to={t.to}
            data-tab={t.id}
            title={t.title}
            aria-current={t.state === "page" ? "page" : undefined}
            data-related={t.state === "related" || undefined}
            className={`${styles.tab} ${i >= FOLD ? styles.extra : ""}`}
          >
            {t.label}
          </Link>
        ),
      )}
      {extra.length > 0 ? (
        copy ? (
          <span className={`${styles.tab} ${styles.moreTab}`}>
            {t("common.more")} <ChevronDown size={14} strokeWidth={2.4} aria-hidden="true" />
          </span>
        ) : (
          <span className={styles.moreWrap}>
            <button
              ref={moreRef}
              type="button"
              className={`${styles.tab} ${styles.moreTab}`}
              aria-expanded={more}
              aria-haspopup="true"
              onClick={() => setMore((o) => !o)}
            >
              {t("common.more")}
              {folded ? (
                <span className="visually-hidden">
                  {t("nav.showingTab", { tab: tabs[current]!.label })}
                </span>
              ) : null}
              <ChevronDown
                size={14}
                strokeWidth={2.4}
                aria-hidden="true"
                className={more ? styles.flip : undefined}
              />
            </button>
            {more ? (
              <ul className={styles.menu} aria-label={t("nav.morePagesAria")}>
                {extra.map((t) => (
                  <li key={t.id}>
                    <Link
                      to={t.to}
                      onClick={() => setMore(false)}
                      aria-current={t.state === "page" ? "page" : undefined}
                      data-on={t.state !== null || undefined}
                    >
                      {t.label}
                    </Link>
                  </li>
                ))}
              </ul>
            ) : null}
          </span>
        )
      ) : null}
    </>
  );

  return (
    <nav aria-label={label} className={styles.nav}>
      <div className={styles.scroller}>
        <div ref={track} className={styles.track}>
          {row(false)}
          <span ref={pill} className={styles.pill} aria-hidden="true" style={{ opacity: 0 }}>
            {row(true)}
          </span>
        </div>
      </div>
    </nav>
  );
}
