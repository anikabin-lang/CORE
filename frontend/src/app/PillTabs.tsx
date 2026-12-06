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
    const place = (animated: boolean) => {
      let el = currentId
        ? box.querySelector<HTMLElement>(`[data-tab="${CSS.escape(currentId)}"]`)
        : null;
      if (el && !el.offsetWidth) el = moreRef.current; // folded into More
      if (!el || !el.offsetWidth) {
        p.style.opacity = "0";
        last.current = null;
        return;
      }
      const L = el.offsetLeft;
      const R = box.scrollWidth - (el.offsetLeft + el.offsetWidth);
      const right = last.current !== null && L > last.current;
      const moving = animated && last.current !== null;
      p.style.setProperty("--dl", moving ? (right ? "0.55s" : "0.36s") : "0s");
      p.style.setProperty("--dr", moving ? (right ? "0.36s" : "0.55s") : "0s");
      p.style.setProperty("--el", right ? "var(--in-out)" : "var(--calm)");
      p.style.setProperty("--er", right ? "var(--calm)" : "var(--in-out)");
      p.style.setProperty("--l", `${L}px`);
      p.style.setProperty("--r", `${R}px`);
      p.style.setProperty("--t", `${el.offsetTop}px`);
      p.style.setProperty("--b", `${box.offsetHeight - (el.offsetTop + el.offsetHeight)}px`);
      p.style.opacity = "1";
      last.current = L;
      // keep the current tab in view where the row scrolls (phones)
      const scroller = box.parentElement;
      if (scroller && scroller.scrollWidth > scroller.clientWidth) {
        const want = L - (scroller.clientWidth - el.offsetWidth) / 2;
        scroller.scrollTo({ left: Math.max(0, want), behavior: animated ? "smooth" : "auto" });
      }
    };
    place(true);
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => place(false));
    ro.observe(box);
    return () => ro.disconnect();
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
