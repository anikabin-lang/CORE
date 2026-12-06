import type { ReactNode } from "react";
import { Link } from "react-router";
import { Info, ArrowRight } from "lucide-react";

import { LoadingState } from "../../components/States";
import { useI18n } from "../../i18n/I18nProvider";

import {
  CountUp,
  Donut,
  Gauge,
  Heatmap,
  MiniBars,
  MiniRing,
  Spark,
  WeeklyColumns,
  type Week,
} from "./DashboardCharts";
import styles from "./DashboardPage.module.css";
import {
  COUNT_LIMIT,
  WEEKS,
  tally,
  tallyText,
  useInspectionsByStatus,
  useLoadTimeline,
  useLoadsByOrigin,
  useLoadsByStatus,
  useProjectsByStatus,
  weekStart,
  type Tally,
  type Timeline,
} from "./queries";

type Tone = "sky" | "mint" | "lemon" | "coral";

function Tile({
  tone,
  i,
  title,
  note,
  value,
  failed,
  sub,
  more,
  children,
}: {
  tone: Tone;
  i: number;
  title: string;
  note: string;
  value: Tally | undefined;
  failed: boolean;
  sub: ReactNode;
  more: { to: string; label: string };
  children?: ReactNode;
}) {
  const { t } = useI18n();
  return (
    <article
      className={`${styles.tile} ${styles[tone]}`}
      style={{ animationDelay: `${270 + i * 80}ms` }}
      aria-label={title}
      aria-describedby={`tile-note-${i}`}
    >
      <h3 className={styles.tileTitle} title={note}>
        {title} <Info size={14} aria-hidden="true" className={styles.info} />
      </h3>
      <span id={`tile-note-${i}`} className="visually-hidden">
        {note}
      </span>
      <div className={styles.tileBody}>
        <div className={styles.tileFigures}>
          <p className={styles.tileValue}>
            {value ? <CountUp value={value.n} suffix={value.more ? "+" : ""} /> : "—"}
          </p>
          <p className={styles.tileSub}>{failed ? t("dashboard.couldNotCount") : sub}</p>
        </div>
        <div className={styles.tileMini}>{value ? children : null}</div>
      </div>
      <Link to={more.to} className={styles.tileMore}>
        {more.label}
      </Link>
    </article>
  );
}

const DAY = 86_400_000;

/** Weekly counts and the weekday-by-hour grid from the loads read, by date received. */
function shape(t: Timeline) {
  const weeks: Week[] = Array.from({ length: WEEKS }, (_, i) => {
    const start = new Date(t.from);
    start.setDate(start.getDate() + i * 7);
    return { start, count: 0, partial: t.completeFrom > start };
  });
  const cells = Array.from({ length: 4 }, () => Array<number>(7).fill(0));
  const since28 = Date.now() - 28 * DAY;
  let last28 = 0;
  for (const l of t.loads) {
    const at = new Date(l.received_at);
    if (at < t.from) continue;
    const w = Math.round((weekStart(at).getTime() - t.from.getTime()) / (7 * DAY));
    const week = weeks[w];
    if (week) week.count++;
    const part = Math.min(3, Math.floor(at.getHours() / 6));
    const day = (at.getDay() + 6) % 7;
    cells[part]![day]!++;
    if (at.getTime() >= since28) last28++;
  }
  const last28Tally: Tally = { n: last28, more: t.completeFrom.getTime() > since28 };
  return { weeks, cells, last28: last28Tally, partial: weeks.some((w) => w.partial) };
}

/** The share of decided loads that were accepted, only when both counts are exact. */
function acceptance(
  acc: Tally | undefined,
  rej: Tally | undefined,
  t: ReturnType<typeof useI18n>["t"],
  formatNumber: ReturnType<typeof useI18n>["formatNumber"],
) {
  if (!acc || !rej) return { rate: null, note: t("dashboard.acceptanceCounting") };
  if (acc.more || rej.more) {
    return {
      rate: null,
      note: t("dashboard.acceptanceTooMany", { limit: formatNumber(COUNT_LIMIT) }),
    };
  }
  const decided = acc.n + rej.n;
  if (decided === 0) return { rate: null, note: t("dashboard.acceptanceZero") };
  return {
    rate: acc.n / decided,
    note:
      decided === 1
        ? t("dashboard.acceptanceSummarySingle", {
            acc: formatNumber(acc.n),
            rej: formatNumber(rej.n),
          })
        : t("dashboard.acceptanceSummary", {
            acc: formatNumber(acc.n),
            rej: formatNumber(rej.n),
            total: formatNumber(decided),
          }),
  };
}

/* The validated categorical series (workspace.css), in fixed order. */
const ORIGIN_COLOURS = {
  own_project: "var(--cb-series-1)",
  external: "var(--cb-series-2)",
  unknown: "var(--cb-series-3)",
};

export interface DashboardAnalyticsProps {
  orgId: string;
  base: string;
  openTally: Tally | undefined;
  openFailed: boolean;
  reviewedTally: Tally | undefined;
  reviewedFailed: boolean;
  activeTally: Tally | undefined;
  activeFailed: boolean;
}

type Series = ReturnType<typeof shape>;
type Translate = ReturnType<typeof useI18n>["t"];

interface Tallies {
  received: Tally | undefined;
  inspecting: Tally | undefined;
  reviewed: Tally | undefined;
  accepted: Tally | undefined;
  rejected: Tally | undefined;
  open: Tally | undefined;
  done: Tally | undefined;
  planned: Tally | undefined;
  active: Tally | undefined;
  completed: Tally | undefined;
}

/** Share of inspections that are done, when both counts are exact and there is something to show. */
function doneShare(open: Tally | undefined, done: Tally | undefined): number | null {
  if (!open || !done || open.more || done.more) return null;
  const total = open.n + done.n;
  return total > 0 ? done.n / total : null;
}

function StatTiles({
  base,
  tallies,
  series,
  timelineFailed,
  openFailed,
  reviewedFailed,
  activeFailed,
}: {
  base: string;
  tallies: Tallies;
  series: Series | null;
  timelineFailed: boolean;
  openFailed: boolean;
  reviewedFailed: boolean;
  activeFailed: boolean;
}) {
  const { t } = useI18n();
  const ringShare = doneShare(tallies.open, tallies.done);
  return (
    <section aria-label={t("dashboard.keyFiguresAria")} className={styles.tiles}>
      <Tile
        tone="sky"
        i={0}
        title={t("dashboard.tileWaitingTitle")}
        note={t("dashboard.tileWaitingNote")}
        value={tallies.reviewed}
        failed={reviewedFailed}
        sub={t("dashboard.tileWaitingSub", {
          received: tallyText(tallies.received),
          inspecting: tallyText(tallies.inspecting),
        })}
        more={{ to: `${base}/loads?status=reviewed`, label: t("dashboard.tileWaitingLink") }}
      >
        <MiniBars
          values={[tallies.received?.n ?? 0, tallies.inspecting?.n ?? 0, tallies.reviewed?.n ?? 0]}
        />
      </Tile>
      <Tile
        tone="mint"
        i={1}
        title={t("dashboard.tileOpenInspectionsTitle")}
        note={t("dashboard.tileOpenInspectionsNote")}
        value={tallies.open}
        failed={openFailed}
        sub={t("dashboard.tileOpenInspectionsSub", { done: tallyText(tallies.done) })}
        more={{
          to: `${base}/inspections?status=open`,
          label: t("dashboard.tileOpenInspectionsLink"),
        }}
      >
        {ringShare !== null ? <MiniRing share={ringShare} /> : null}
      </Tile>
      <Tile
        tone="lemon"
        i={2}
        title={t("dashboard.tileActiveProjectsTitle")}
        note={t("dashboard.tileActiveProjectsNote")}
        value={tallies.active}
        failed={activeFailed}
        sub={t("dashboard.tileActiveProjectsSub", {
          planned: tallyText(tallies.planned),
          completed: tallyText(tallies.completed),
        })}
        more={{
          to: `${base}/projects?status=active`,
          label: t("dashboard.tileActiveProjectsLink"),
        }}
      >
        <MiniBars
          values={[tallies.planned?.n ?? 0, tallies.completed?.n ?? 0, tallies.active?.n ?? 0]}
        />
      </Tile>
      <Tile
        tone="coral"
        i={3}
        title={t("dashboard.tileReceived28Title")}
        note={t("dashboard.tileReceived28Note")}
        value={series?.last28}
        failed={timelineFailed}
        sub={t("dashboard.tileReceived28Sub")}
        more={{ to: `${base}/loads`, label: t("dashboard.tileReceived28Link") }}
      >
        {series ? <Spark values={series.weeks.map((w) => w.count)} /> : null}
      </Tile>
    </section>
  );
}

function AcceptancePane({
  base,
  accepted,
  rejected,
}: {
  base: string;
  accepted: Tally | undefined;
  rejected: Tally | undefined;
}) {
  const { t, formatNumber } = useI18n();
  const gauge = acceptance(accepted, rejected, t, formatNumber);
  return (
    <section
      className={`${styles.pane} ${styles.callout} ${styles.span4}`}
      aria-label={t("dashboard.acceptanceTitle")}
    >
      <header className={styles.paneHead}>
        <h2>{t("dashboard.acceptanceTitle")}</h2>
        <span className={styles.paneNote}>{t("dashboard.decidedLoads")}</span>
      </header>
      <Gauge
        rate={gauge.rate}
        label={
          gauge.rate === null
            ? t("dashboard.acceptanceNotShown")
            : t("dashboard.acceptanceGaugeLabel", { pct: Math.round(gauge.rate * 100) })
        }
      />
      <p className={styles.calloutNote}>{gauge.note}</p>
      <Link to={`${base}/loads?status=reviewed`} className={styles.calloutLink}>
        {t("dashboard.reviewWaitingLink")} <ArrowRight size={14} aria-hidden="true" />
      </Link>
    </section>
  );
}

function weeklyNote(t: Translate, series: Series | null, count: string): string {
  if (!series) return t("dashboard.weeklyFallback", { weeks: WEEKS });
  const key = series.partial ? "dashboard.weeklySummaryPartial" : "dashboard.weeklySummaryExact";
  return t(key, { count, weeks: WEEKS });
}

/** A chart pane that shows a spinner, an error line, or the chart. */
function PaneBody({
  state,
  children,
}: {
  state: "loading" | "error" | "ready";
  children: ReactNode;
}) {
  const { t } = useI18n();
  if (state === "loading") return <LoadingState />;
  if (state === "error") return <p className={styles.quiet}>{t("dashboard.weeklyLoadError")}</p>;
  return <>{children}</>;
}

function WeeklyPane({
  timeline,
  series,
}: {
  timeline: { isPending: boolean; isError: boolean };
  series: Series | null;
}) {
  const { t, formatNumber } = useI18n();
  const total = series ? series.weeks.reduce((sum, w) => sum + w.count, 0) : 0;
  let state: "loading" | "error" | "ready" = "ready";
  if (timeline.isPending) state = "loading";
  else if (timeline.isError) state = "error";
  return (
    <section className={`${styles.pane} ${styles.span8}`} aria-label={t("dashboard.weeklyTitle")}>
      <header className={styles.paneHead}>
        <h2>{t("dashboard.weeklyTitle")}</h2>
        <span className={styles.paneNote}>{weeklyNote(t, series, formatNumber(total))}</span>
      </header>
      <PaneBody state={state}>{series ? <WeeklyColumns weeks={series.weeks} /> : null}</PaneBody>
    </section>
  );
}

function HeatmapPane({
  timeline,
  series,
}: {
  timeline: { isError: boolean; data: Timeline | undefined };
  series: Series | null;
}) {
  const { t, formatNumber } = useI18n();
  let state: "loading" | "error" | "ready" = "loading";
  if (series) state = "ready";
  else if (timeline.isError) state = "error";
  return (
    <section className={`${styles.pane} ${styles.span7}`} aria-label={t("dashboard.heatmapTitle")}>
      <header className={styles.paneHead}>
        <h2>{t("dashboard.heatmapTitle")}</h2>
        <span className={styles.paneNote}>
          {t("dashboard.heatmapSub", { weeks: WEEKS })}
          {series?.partial
            ? t("dashboard.heatmapSubPartial", {
                count: formatNumber(timeline.data?.loads.length ?? 0),
              })
            : ""}
        </span>
      </header>
      <PaneBody state={state}>{series ? <Heatmap cells={series.cells} /> : null}</PaneBody>
    </section>
  );
}

interface OriginQuery {
  data: Parameters<typeof tally>[0];
  isError: boolean;
}

function OriginsPane({
  own,
  external,
  unknown,
}: {
  own: OriginQuery;
  external: OriginQuery;
  unknown: OriginQuery;
}) {
  const { t, formatNumber } = useI18n();
  const origins = [
    { kind: "own_project" as const, label: t("dashboard.originsOwn"), q: own },
    { kind: "external" as const, label: t("dashboard.originsExternal"), q: external },
    { kind: "unknown" as const, label: t("dashboard.originsUnknown"), q: unknown },
  ];
  const tallies = origins.map((o) => tally(o.q.data));
  const ready = tallies.filter((x): x is Tally => x !== undefined);
  const complete = ready.length === tallies.length;
  const sum = ready.reduce((acc, x) => acc + x.n, 0);
  const anyMore = ready.some((x) => x.more);
  return (
    <section className={`${styles.pane} ${styles.span5}`} aria-label={t("dashboard.originsTitle")}>
      <header className={styles.paneHead}>
        <h2>{t("dashboard.originsTitle")}</h2>
        <span className={styles.paneNote}>{t("dashboard.originsNote")}</span>
      </header>
      {origins.some((o) => o.q.isError) ? (
        <p className={styles.quiet}>{t("dashboard.originsError")}</p>
      ) : complete ? (
        <Donut
          total={`${formatNumber(sum)}${anyMore ? "+" : ""}`}
          exact={!anyMore}
          parts={origins.map((o, i) => ({
            label: o.label,
            value: ready[i]!.n,
            text: tallyText(ready[i]),
            colour: ORIGIN_COLOURS[o.kind],
          }))}
        />
      ) : (
        <LoadingState />
      )}
    </section>
  );
}

/**
 * Lazy-loaded Facility Overview analytics section: fetches chart-only counts and renders
 * tiles, gauge, weekly arrival columns, activity heatmap, and origin breakdown asynchronously
 * without delaying above-the-fold workflow cards or recent activity panels.
 */
export function DashboardAnalytics({
  orgId,
  base,
  openTally,
  openFailed,
  reviewedTally,
  reviewedFailed,
  activeTally,
  activeFailed,
}: DashboardAnalyticsProps) {
  const received = useLoadsByStatus(orgId, "received");
  const inspecting = useLoadsByStatus(orgId, "inspecting");
  const accepted = useLoadsByStatus(orgId, "accepted");
  const rejected = useLoadsByStatus(orgId, "rejected");
  const doneInspections = useInspectionsByStatus(orgId, "completed");
  const planned = useProjectsByStatus(orgId, "planned");
  const completed = useProjectsByStatus(orgId, "completed");
  const own = useLoadsByOrigin(orgId, "own_project");
  const external = useLoadsByOrigin(orgId, "external");
  const unknown = useLoadsByOrigin(orgId, "unknown");
  const timeline = useLoadTimeline(orgId);

  const tallies: Tallies = {
    received: tally(received.data),
    inspecting: tally(inspecting.data),
    reviewed: reviewedTally,
    accepted: tally(accepted.data),
    rejected: tally(rejected.data),
    open: openTally,
    done: tally(doneInspections.data),
    planned: tally(planned.data),
    active: activeTally,
    completed: tally(completed.data),
  };
  const series = timeline.data ? shape(timeline.data) : null;

  return (
    <div className={styles.analyticsBody}>
      <StatTiles
        base={base}
        tallies={tallies}
        series={series}
        timelineFailed={timeline.isError}
        openFailed={openFailed}
        reviewedFailed={reviewedFailed}
        activeFailed={activeFailed}
      />
      <div className={styles.board}>
        <AcceptancePane base={base} accepted={tallies.accepted} rejected={tallies.rejected} />
        <WeeklyPane timeline={timeline} series={series} />
        <HeatmapPane timeline={timeline} series={series} />
        <OriginsPane own={own} external={external} unknown={unknown} />
      </div>
    </div>
  );
}
