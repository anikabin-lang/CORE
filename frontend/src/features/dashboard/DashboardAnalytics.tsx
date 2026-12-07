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
import type { DashboardSummary } from "../../api/types";

import { COUNT_LIMIT, WEEKS, exact, tallyText, useDashboardSummary, type Tally } from "./queries";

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

/** Weekly counts and the weekday-by-part-of-day grid, as the server counted them (D-053). */
function shape(summary: DashboardSummary) {
  const weeks: Week[] = summary.weeks.map((w) => {
    // "YYYY-MM-DD" is a calendar date in the viewer's zone: midnight local, not UTC.
    return { start: new Date(`${w.start}T00:00:00`), count: w.count, partial: false };
  });
  return {
    weeks,
    cells: summary.heatmap,
    last28: { n: summary.loads_last_28_days, more: false } satisfies Tally,
    partial: false,
  };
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
  timeline: { isError: boolean };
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
            ? t("dashboard.heatmapSubPartial", { count: formatNumber(COUNT_LIMIT) })
            : ""}
        </span>
      </header>
      <PaneBody state={state}>{series ? <Heatmap cells={series.cells} /> : null}</PaneBody>
    </section>
  );
}

function OriginsPane({
  counts,
  failed,
}: {
  counts: DashboardSummary["loads_by_origin"] | undefined;
  failed: boolean;
}) {
  const { t, formatNumber } = useI18n();
  const origins = [
    { kind: "own_project" as const, label: t("dashboard.originsOwn") },
    { kind: "external" as const, label: t("dashboard.originsExternal") },
    { kind: "unknown" as const, label: t("dashboard.originsUnknown") },
  ];
  const sum = counts ? origins.reduce((acc, o) => acc + (counts[o.kind] ?? 0), 0) : 0;
  return (
    <section className={`${styles.pane} ${styles.span5}`} aria-label={t("dashboard.originsTitle")}>
      <header className={styles.paneHead}>
        <h2>{t("dashboard.originsTitle")}</h2>
        <span className={styles.paneNote}>{t("dashboard.originsNote")}</span>
      </header>
      {failed ? (
        <p className={styles.quiet}>{t("dashboard.originsError")}</p>
      ) : counts ? (
        <Donut
          total={formatNumber(sum)}
          exact
          parts={origins.map((o) => ({
            label: o.label,
            value: counts[o.kind] ?? 0,
            text: tallyText(exact(counts[o.kind] ?? 0)),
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
  const summary = useDashboardSummary(orgId);
  const d = summary.data;
  const tallies: Tallies = {
    received: exact(d?.loads_by_status.received),
    inspecting: exact(d?.loads_by_status.inspecting),
    reviewed: reviewedTally,
    accepted: exact(d?.loads_by_status.accepted),
    rejected: exact(d?.loads_by_status.rejected),
    open: openTally,
    done: exact(d?.inspections_by_status.completed),
    planned: exact(d?.projects_by_status.planned),
    active: activeTally,
    completed: exact(d?.projects_by_status.completed),
  };
  const series = d ? shape(d) : null;
  const timeline = { isPending: summary.isPending, isError: summary.isError };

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
        <OriginsPane counts={d?.loads_by_origin} failed={summary.isError} />
      </div>
    </div>
  );
}
