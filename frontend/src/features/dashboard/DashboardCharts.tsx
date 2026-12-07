import { useEffect, useId, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";

import { useI18n } from "../../i18n/I18nProvider";

import styles from "./DashboardCharts.module.css";

/* The dashboard's figures, drawn in plain SVG and HTML. Every one of them is fed real counts
   from list endpoints; none of them invents a value, a delta or a forecast (D-040). */

const still = () =>
  typeof window === "undefined" ||
  typeof window.matchMedia !== "function" ||
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** A number that counts up to its value. Screen readers get the final value at once.
 *  Frames write the text node directly, so the count-up costs no React renders. */
export function CountUp({ value, suffix = "" }: { value: number; suffix?: string }) {
  const { locale } = useI18n();
  const shown = useRef<HTMLSpanElement>(null);
  const from = useRef(0);
  const reduce = still();
  const final = `${value.toLocaleString(locale)}${suffix}`;
  // React renders the starting text once and never changes it, so it never overwrites a frame.
  const [start] = useState(() => `${(0).toLocaleString(locale)}${suffix}`);
  useEffect(() => {
    const el = shown.current;
    if (reduce || !el) return;
    const a = from.current;
    const t0 = performance.now();
    let raf = 0;
    const tick = (t: number) => {
      const k = Math.min(1, (t - t0) / 1100);
      const v = a + (value - a) * (1 - (1 - k) ** 3);
      from.current = v;
      el.textContent = `${Math.round(v).toLocaleString(locale)}${suffix}`;
      if (k < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, reduce, locale, suffix]);
  return (
    <>
      <span aria-hidden="true" ref={shown}>
        {reduce ? final : start}
      </span>
      <span className="visually-hidden">{final}</span>
    </>
  );
}

/** Letters rise out of a mask, word by word. The heading's name is the plain text. */
export function RiseTitle({ text }: { text: string }) {
  let n = 0;
  const words = text.split(" ");
  return (
    <h1 aria-label={text} className={styles.rise}>
      {words.map((w, wi) => (
        <span key={`${wi}-${w}`} aria-hidden="true" className={styles.word}>
          {[...w].map((c, ci) => (
            <span key={ci} style={{ "--d": `${n++ * 22}ms` } as CSSProperties}>
              {c}
            </span>
          ))}
          {wi < words.length - 1 ? " " : null}
        </span>
      ))}
    </h1>
  );
}

/** A few bars side by side; the last is the one the tile is about. */
export function MiniBars({ values }: { values: number[] }) {
  const max = Math.max(1, ...values);
  return (
    <span className={styles.miniBars} aria-hidden="true">
      {values.map((v, i) => (
        <span key={i}>
          <i
            style={{ "--h": `${(v / max) * 100}%`, "--d": `${400 + i * 80}ms` } as CSSProperties}
            data-on={i === values.length - 1 || undefined}
          />
        </span>
      ))}
    </span>
  );
}

/** A share as a ring, with the percentage in the middle. */
export function MiniRing({ share }: { share: number }) {
  return (
    <span className={styles.miniRing} aria-hidden="true">
      <svg viewBox="0 0 44 44">
        <circle cx="22" cy="22" r="17" className={styles.ringTrack} />
        {share > 0 ? (
          <circle
            cx="22"
            cy="22"
            r="17"
            pathLength={100}
            className={styles.ringFill}
            style={{ "--v": share * 100 } as CSSProperties}
          />
        ) : null}
      </svg>
      <b>{Math.round(share * 100)}%</b>
    </span>
  );
}

/** A line through a short series, ending on a dot. */
export function Spark({ values }: { values: number[] }) {
  const id = useId().replace(/:/g, "");
  if (values.length < 2) return null;
  const max = Math.max(1, ...values);
  const xy = values.map(
    (v, i) => [4 + (i * 76) / (values.length - 1), 34 - (v / max) * 28] as const,
  );
  const line = xy.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
  const end = xy[xy.length - 1]!;
  return (
    <svg viewBox="0 0 84 40" className={styles.spark} aria-hidden="true">
      <defs>
        <linearGradient id={`${id}g`} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="currentColor" stopOpacity="0.22" />
          <stop offset="1" stopColor="currentColor" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={`${line} L80 40 L4 40 Z`} fill={`url(#${id}g)`} />
      <path d={line} pathLength={1} className={styles.sparkLine} />
      <circle cx={end[0]} cy={end[1]} r={4} className={styles.sparkDot} />
    </svg>
  );
}

const TICKS = 31;
const ARC = "M30 125 A90 90 0 0 1 210 125";

/** A half-circle meter for a rate between 0 and 1; null shows an empty meter and a dash. */
export function Gauge({ rate, label }: { rate: number | null; label: string }) {
  const { t } = useI18n();
  const id = useId().replace(/:/g, "");
  const [on, setOn] = useState(still());
  useEffect(() => {
    const t = requestAnimationFrame(() => setOn(true));
    return () => cancelAnimationFrame(t);
  }, []);
  const v = rate === null ? 0 : Math.max(0, Math.min(1, rate));
  const lit = rate === null ? -1 : Math.round(v * (TICKS - 1));
  const a = Math.PI - v * Math.PI;
  return (
    <div className={styles.gauge}>
      <svg viewBox="0 0 240 136" role="img" aria-label={label}>
        <defs>
          <linearGradient id={`${id}g`} x1="0" x2="1" y1="0" y2="0">
            <stop offset="0" style={{ stopColor: "var(--cb-c2)" }} />
            <stop offset="0.55" style={{ stopColor: "var(--cb-c1)" }} />
            <stop offset="1" style={{ stopColor: "var(--cb-c4)" }} />
          </linearGradient>
        </defs>
        {Array.from({ length: TICKS }, (_, i) => {
          const t = Math.PI - (i / (TICKS - 1)) * Math.PI;
          const r2 = i % 5 === 0 ? 113 : 109;
          return (
            <line
              key={i}
              x1={120 + 104 * Math.cos(t)}
              y1={125 - 104 * Math.sin(t)}
              x2={120 + r2 * Math.cos(t)}
              y2={125 - r2 * Math.sin(t)}
              className={styles.tick}
              data-lit={(on && i <= lit) || undefined}
              style={{ transitionDelay: `${300 + i * 25}ms` }}
            />
          );
        })}
        <path d={ARC} className={styles.arcTrack} />
        {rate !== null ? (
          <>
            <path
              d={ARC}
              pathLength={100}
              stroke={`url(#${id}g)`}
              className={styles.arcFill}
              style={{ strokeDashoffset: on ? 100 - v * 100 : 100 }}
            />
            <g className={styles.knob} data-on={on || undefined}>
              <circle cx={120 + 90 * Math.cos(a)} cy={125 - 90 * Math.sin(a)} r={10} />
              <circle
                cx={120 + 90 * Math.cos(a)}
                cy={125 - 90 * Math.sin(a)}
                r={4}
                className={styles.knobDot}
              />
            </g>
          </>
        ) : null}
      </svg>
      <div className={styles.gaugeValue} aria-hidden="true">
        <b>{rate === null ? "—" : <CountUp value={Math.round(v * 100)} suffix="%" />}</b>
        <small>{t("dashboard.acceptanceGaugeSmall")}</small>
      </div>
    </div>
  );
}

export interface Week {
  start: Date;
  count: number;
  /** Older loads were not read, so this week may hold more. */
  partial: boolean;
}

const shortDate = (d: Date, locale: string) =>
  d.toLocaleDateString(locale, { day: "numeric", month: "short" });

/** Nice round axis top for small counts. */
function axisTop(max: number) {
  if (max <= 4) return 4;
  const step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500];
  const s = step.find((x) => x * 4 >= max) ?? Math.ceil(max / 4);
  return s * 4;
}

/** Columns per week with a lens that travels to the week being read. */
export function WeeklyColumns({ weeks }: { weeks: Week[] }) {
  const { t, locale } = useI18n();
  const last = weeks.length - 1;
  const [pinned, setPinned] = useState(last);
  const [shown, setShown] = useState(last);
  const cols = useRef<(HTMLButtonElement | null)[]>([]);
  const top = axisTop(Math.max(0, ...weeks.map((w) => w.count)));
  const cur = weeks[shown];
  const avg = weeks.length ? weeks.reduce((s, w) => s + w.count, 0) / weeks.length : 0;
  const onKey = (i: number) => (e: KeyboardEvent<HTMLButtonElement>) => {
    const n =
      e.key === "ArrowRight"
        ? i + 1
        : e.key === "ArrowLeft"
          ? i - 1
          : e.key === "Home"
            ? 0
            : e.key === "End"
              ? last
              : -1;
    if (n < 0 || n > last) return;
    e.preventDefault();
    setPinned(n);
    setShown(n);
    cols.current[n]?.focus();
  };
  const text = (w: Week) => {
    const base =
      w.count === 1
        ? t("dashboard.weekAriaLabelSingle", { date: shortDate(w.start, locale) })
        : t("dashboard.weekAriaLabel", {
            date: shortDate(w.start, locale),
            count: w.count.toLocaleString(locale),
          });
    return `${base}${w.partial ? t("dashboard.weekAriaPartial") : ""}`;
  };
  return (
    <div className={styles.weekly}>
      <div className={styles.plot}>
        <div className={styles.grid} aria-hidden="true">
          {[4, 3, 2, 1, 0].map((k) => (
            <div key={k}>
              <span>{((top * k) / 4).toLocaleString(locale)}</span>
            </div>
          ))}
        </div>
        {avg > 0 ? (
          <div
            className={styles.avg}
            style={{ "--y": `${100 - (avg / top) * 100}%` } as CSSProperties}
            aria-hidden="true"
          >
            <span>
              {t("dashboard.weeklyAvg", {
                avg: avg < 10 ? avg.toFixed(1) : String(Math.round(avg)),
                plus: weeks.some((w) => w.partial) ? "+" : "",
              })}
            </span>
          </div>
        ) : null}
        <div
          className={styles.columns}
          role="group"
          aria-label={t("dashboard.weeklyGroupAria")}
          onPointerLeave={() => setShown(pinned)}
          style={{ gridTemplateColumns: `repeat(${weeks.length}, minmax(0, 1fr))` }}
        >
          {weeks.map((w, i) => (
            <button
              key={w.start.toISOString()}
              ref={(el) => {
                cols.current[i] = el;
              }}
              type="button"
              tabIndex={i === pinned ? 0 : -1}
              aria-label={text(w)}
              aria-pressed={i === pinned}
              className={styles.column}
              onPointerEnter={(e) => e.pointerType === "mouse" && setShown(i)}
              onFocus={() => setShown(i)}
              onClick={() => {
                setPinned(i);
                setShown(i);
              }}
              onKeyDown={onKey(i)}
            >
              <span className={styles.bar}>
                <i
                  data-on={i === shown || undefined}
                  data-partial={w.partial || undefined}
                  style={
                    {
                      "--h": `${(w.count / top) * 100}%`,
                      "--d": `${300 + i * 40}ms`,
                    } as CSSProperties
                  }
                />
              </span>
              <span className={styles.tickLabel} aria-hidden="true">
                {i % 2 === last % 2 ? shortDate(w.start, locale) : ""}
              </span>
            </button>
          ))}
          {cur ? (
            <div
              className={styles.tip}
              aria-hidden="true"
              style={
                {
                  "--x": `${((shown + 0.5) / weeks.length) * 100}%`,
                  "--y": `${100 - (cur.count / top) * 100}%`,
                  "--shift": `${-10 - (shown / Math.max(1, last)) * 80}%`,
                } as CSSProperties
              }
            >
              <b>{t("dashboard.weekOf", { date: shortDate(cur.start, locale) })}</b>
              <span>
                {cur.count === 1
                  ? t("dashboard.weekTooltipCountSingle")
                  : t("dashboard.weekTooltipCount", { count: cur.count.toLocaleString(locale) })}
              </span>
              {cur.partial ? <em>{t("dashboard.weekPartialNote")}</em> : null}
            </div>
          ) : null}
        </div>
      </div>
      <p className="visually-hidden" aria-live="polite">
        {cur ? text(cur) : ""}
      </p>
    </div>
  );
}

const PARTS = ["00–06", "06–12", "12–18", "18–24"];

/** Day of week by quarter of the day; darker amber is busier. `cells[part][day]`. */
export function Heatmap({ cells }: { cells: number[][] }) {
  const { t, locale } = useI18n();
  const days = [
    t("dashboard.daysShort.mon"),
    t("dashboard.daysShort.tue"),
    t("dashboard.daysShort.wed"),
    t("dashboard.daysShort.thu"),
    t("dashboard.daysShort.fri"),
    t("dashboard.daysShort.sat"),
    t("dashboard.daysShort.sun"),
  ];
  const max = Math.max(0, ...cells.flat());
  const level = (v: number) => (v <= 0 || max === 0 ? 0 : Math.max(1, Math.ceil((v / max) * 4)));
  const [hot, setHot] = useState<[number, number] | null>(null);
  let best: [number, number, number] | null = null;
  cells.forEach((row, r) =>
    row.forEach((v, c) => {
      if (v > 0 && (!best || v > best[2])) best = [r, c, v];
    }),
  );
  const b = best as [number, number, number] | null;
  const summary = b
    ? b[2] === 1
      ? t("dashboard.heatmapBusiestSingle", { day: days[b[1]] ?? "", part: PARTS[b[0]] ?? "" })
      : t("dashboard.heatmapBusiest", {
          day: days[b[1]] ?? "",
          part: PARTS[b[0]] ?? "",
          count: b[2].toLocaleString(locale),
        })
    : t("dashboard.heatmapNone");
  const h = hot ? (cells[hot[0]]?.[hot[1]] ?? 0) : null;
  return (
    <div className={styles.heat}>
      <div
        className={styles.heatGrid}
        role="img"
        aria-label={summary}
        onPointerLeave={() => setHot(null)}
      >
        <span />
        {days.map((d, i) => (
          <span key={i} className={styles.axis}>
            {d}
          </span>
        ))}
        {cells.map((row, r) => (
          <div key={PARTS[r]} className={styles.heatRow}>
            <span className={styles.axis}>{PARTS[r]}</span>
            {row.map((v, c) => (
              <i
                key={c}
                data-level={level(v)}
                data-hot={(hot && hot[0] === r && hot[1] === c) || undefined}
                style={{ "--d": `${400 + (r * 7 + c) * 22}ms` } as CSSProperties}
                onPointerEnter={() => setHot([r, c])}
              />
            ))}
          </div>
        ))}
      </div>
      <div className={styles.heatFoot} aria-hidden="true">
        <span>
          {hot && h !== null
            ? h === 1
              ? t("dashboard.heatmapTooltipSingle", {
                  day: days[hot[1]] ?? "",
                  part: PARTS[hot[0]] ?? "",
                })
              : t("dashboard.heatmapTooltip", {
                  day: days[hot[1]] ?? "",
                  part: PARTS[hot[0]] ?? "",
                  count: h.toLocaleString(locale),
                })
            : summary}
        </span>
        <span className={styles.scale}>
          <span>0</span>
          {[0, 1, 2, 3, 4].map((l) => (
            <i key={l} data-level={l} />
          ))}
          <span>{max}</span>
        </span>
      </div>
    </div>
  );
}

export interface Part {
  label: string;
  value: number;
  /** Shown instead of the value when the count is a lower bound. */
  text: string;
  colour: string;
}

const GAP = 1.6;

/** A ring of parts with the hovered (or largest) part's share in the middle. */
export function Donut({
  parts,
  exact,
  total: totalText,
}: {
  parts: Part[];
  exact: boolean;
  total: string;
}) {
  const { t } = useI18n();
  const total = parts.reduce((s, p) => s + p.value, 0);
  const [focus, setFocus] = useState(-1);
  const big = parts.reduce((bi, p, j) => (p.value > (parts[bi]?.value ?? 0) ? j : bi), 0);
  const k = focus < 0 ? big : focus;
  const p = parts[k];
  let acc = 0;
  const segs = parts.map((x) => {
    const s = { start: acc, len: total ? (x.value / total) * 100 : 0 };
    acc += s.len;
    return s;
  });
  const showRing = exact && total > 0;
  return (
    <div className={styles.donut}>
      <div className={styles.donutSide}>
        <p className={styles.donutTotal}>
          {totalText}
          <small>
            {total === 1 ? t("dashboard.donutLoadSingle") : t("dashboard.donutLoadsAll")}
          </small>
        </p>
        <ul className={styles.legend}>
          {parts.map((x, i) => (
            <li key={x.label}>
              <button
                type="button"
                aria-pressed={focus === i}
                onPointerEnter={() => setFocus(i)}
                onPointerLeave={() => setFocus(-1)}
                onFocus={() => setFocus(i)}
                onBlur={() => setFocus(-1)}
                data-dim={(focus >= 0 && focus !== i) || undefined}
              >
                <i style={{ background: x.colour }} />
                <span>{x.label}</span>
                <b>{x.text}</b>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <div className={styles.ring}>
        <svg
          viewBox="0 0 160 160"
          role="img"
          aria-label={parts.map((x) => `${x.label}: ${x.text}`).join(", ")}
        >
          <circle cx="80" cy="80" r="62" className={styles.donutTrack} />
          {showRing
            ? segs.map((s, i) =>
                s.len > 0 ? (
                  <circle
                    key={parts[i]!.label}
                    cx="80"
                    cy="80"
                    r="62"
                    pathLength={100}
                    className={styles.seg}
                    stroke={parts[i]!.colour}
                    data-dim={(focus >= 0 && focus !== i) || undefined}
                    style={
                      {
                        "--len": Math.max(
                          0.5,
                          s.len - (parts.filter((q) => q.value > 0).length > 1 ? GAP : 0),
                        ),
                        "--rot": `${-90 + (s.start + GAP / 2) * 3.6}deg`,
                        "--d": `${500 + i * 160}ms`,
                      } as CSSProperties
                    }
                  />
                ) : null,
              )
            : null}
        </svg>
        <div className={styles.ringCentre} aria-hidden="true">
          {showRing && p ? (
            <>
              <b>{Math.round((p.value / total) * 100)}%</b>
              <small>{p.label}</small>
            </>
          ) : (
            <>
              <b>{total === 0 ? "0" : "—"}</b>
              <small>{total === 0 ? t("dashboard.donutNoLoads") : t("dashboard.donutMany")}</small>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
