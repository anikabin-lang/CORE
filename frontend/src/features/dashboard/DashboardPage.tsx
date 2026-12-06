import type { ReactNode } from "react";
import { Link } from "react-router";
import { ArrowRight, Building2, Info, Plus, ShieldCheck, Truck } from "lucide-react";

import type { Inspection, Load, Project, Role } from "../../api/types";
import { StatusBadge } from "../../components/Badge";
import { DataTable } from "../../components/DataTable";
import { SourceBadge } from "../../components/MockBadge";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import { useI18n } from "../../i18n/I18nProvider";
import { can, type Permission } from "../../lib/permissions";
import { sentence } from "../../lib/lifecycle";
import { useOrg } from "../organizations/OrgContext";

import {
  CountUp,
  Donut,
  Gauge,
  Heatmap,
  MiniBars,
  MiniRing,
  RiseTitle,
  Spark,
  WeeklyColumns,
  type Week,
} from "./DashboardCharts";
import { DashboardPanel, PanelRow } from "./DashboardPanel";
import styles from "./DashboardPage.module.css";
import {
  COUNT_LIMIT,
  DASHBOARD_LIMIT,
  WEEKS,
  tally,
  tallyText,
  useInspectionsByStatus,
  useLoadTimeline,
  useLoadsByOrigin,
  useLoadsByStatus,
  useProjectsByStatus,
  useRecentInspections,
  useRecentModelRuns,
  weekStart,
  type Tally,
  type Timeline,
} from "./queries";

interface QuickAction {
  to: string;
  labelKey:
    | "dashboard.quickContinueInspection"
    | "dashboard.quickCreateProject"
    | "dashboard.quickLogLoad"
    | "dashboard.quickAddSite"
    | "dashboard.quickInviteMember";
  hintKey: "nav.inspections" | "nav.projects" | "nav.loads" | "nav.sites" | "nav.members";
  needs: Permission;
}

const QUICK_ACTIONS: QuickAction[] = [
  {
    to: "inspections?status=open",
    labelKey: "dashboard.quickContinueInspection",
    hintKey: "nav.inspections",
    needs: "inspection.write",
  },
  {
    to: "projects",
    labelKey: "dashboard.quickCreateProject",
    hintKey: "nav.projects",
    needs: "project.write",
  },
  {
    to: "loads",
    labelKey: "dashboard.quickLogLoad",
    hintKey: "nav.loads",
    needs: "load.write",
  },
  {
    to: "sites",
    labelKey: "dashboard.quickAddSite",
    hintKey: "nav.sites",
    needs: "site.write",
  },
  {
    to: "members",
    labelKey: "dashboard.quickInviteMember",
    hintKey: "nav.members",
    needs: "members.manage",
  },
];

function useWorkflowLabel() {
  const { t } = useI18n();
  return (context: string): string => {
    if (context === "pre_demolition" || context === "pre_demolition_components") {
      return t("dashboard.workflowBefore");
    }
    if (context === "incoming_load" || context === "incoming_load_materials") {
      return t("dashboard.workflowAfter");
    }
    return sentence(context);
  };
}

function QuickActions({ base, role }: { base: string; role: Role }) {
  const { t } = useI18n();
  const actions = QUICK_ACTIONS.filter((a) => can(role, a.needs));
  return (
    <section aria-label={t("dashboard.quickActionsLabel")} className={styles.quick}>
      {actions.length === 0 ? (
        <p className={styles.readOnly}>{t("dashboard.readOnlyNote")}</p>
      ) : (
        <ul className={styles.actions}>
          {actions.map((a) => (
            <li key={a.to}>
              <Link to={`${base}/${a.to}`} className={styles.action} title={t(a.hintKey)}>
                <Plus size={15} aria-hidden="true" />
                {t(a.labelKey)}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function LoadRow({ base, load }: { base: string; load: Load }) {
  const { t, formatDateTime, localizeOrigin } = useI18n();
  const origin =
    load.origin.org_name ?? load.origin.declared_by ?? localizeOrigin(load.origin.kind);
  return (
    <PanelRow
      to={`${base}/loads/${load.id}`}
      title={load.reference}
      meta={`${origin} · ${t("dashboard.receivedAt", { when: formatDateTime(load.received_at) })}`}
      status={<StatusBadge status={load.status} />}
    />
  );
}

function InspectionRow({ base, inspection }: { base: string; inspection: Inspection }) {
  const { t, formatDateTime } = useI18n();
  const workflowLabel = useWorkflowLabel();
  const where = [inspection.zone_or_room, inspection.level, inspection.location_note]
    .filter(Boolean)
    .join(", ");
  return (
    <PanelRow
      to={`${base}/inspections/${inspection.id}`}
      title={t("dashboard.inspectionRowTitle", { workflow: workflowLabel(inspection.context) })}
      meta={`${where || t("dashboard.noAreaNoted")} · ${formatDateTime(inspection.created_at)}`}
      status={<StatusBadge status={inspection.status} />}
    />
  );
}

function ProjectRow({ base, project }: { base: string; project: Project }) {
  const { t, formatDate } = useI18n();
  const meta = [
    project.reference,
    project.start_date
      ? t("dashboard.startedAt", { when: formatDate(project.start_date) })
      : t("dashboard.noStartDate"),
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <PanelRow
      to={`${base}/projects/${project.id}`}
      title={project.name}
      meta={meta}
      status={<StatusBadge status={project.status} />}
    />
  );
}

function RecentModelRuns({
  runs,
  base,
}: {
  runs: ReturnType<typeof useRecentModelRuns>;
  base: string;
}) {
  const { t, formatDateTime } = useI18n();
  const workflowLabel = useWorkflowLabel();
  if (runs.isPending) return <LoadingState />;
  if (runs.isError) return <ErrorState error={runs.error} onRetry={() => void runs.refetch()} />;
  if (runs.data.items.length === 0) {
    return (
      <EmptyState title={t("dashboard.recentRunsEmptyTitle")}>
        {t("dashboard.recentRunsEmptyBody")}
      </EmptyState>
    );
  }
  return (
    <DataTable
      caption={t("dashboard.recentRunsTitle")}
      rows={runs.data.items}
      rowKey={(run) => run.id}
      columns={[
        { header: t("dashboard.colWorkflow"), cell: (run) => workflowLabel(run.context) },
        { header: t("dashboard.colStatus"), cell: (run) => <StatusBadge status={run.status} /> },
        { header: t("dashboard.colQueued"), cell: (run) => formatDateTime(run.queued_at) },
        {
          header: t("dashboard.colInspection"),
          cell: (run) => (
            <Link to={`${base}/inspections/${run.inspection_id}`}>{t("common.open")}</Link>
          ),
        },
        { header: t("dashboard.colSource"), cell: (run) => <SourceBadge source={run.source} /> },
      ]}
    />
  );
}

/* ---------- the figures ---------- */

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

export function DashboardPage() {
  const { orgId, organization, membership } = useOrg();
  const { t, locale, formatNumber, localizeOrgKind, localizeRole } = useI18n();
  const base = `/orgs/${orgId}`;

  const openInspections = useInspectionsByStatus(orgId, "open");
  const recentInspections = useRecentInspections(orgId);
  const active = useProjectsByStatus(orgId, "active");
  const reviewed = useLoadsByStatus(orgId, "reviewed");
  const recentRuns = useRecentModelRuns(orgId);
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

  const tallies = {
    received: tally(received.data),
    inspecting: tally(inspecting.data),
    reviewed: tally(reviewed.data),
    accepted: tally(accepted.data),
    rejected: tally(rejected.data),
    open: tally(openInspections.data),
    done: tally(doneInspections.data),
    planned: tally(planned.data),
    active: tally(active.data),
    completed: tally(completed.data),
  };
  const series = timeline.data ? shape(timeline.data) : null;
  const gauge = acceptance(tallies.accepted, tallies.rejected, t, formatNumber);
  const ringShare =
    tallies.open &&
    tallies.done &&
    !tallies.open.more &&
    !tallies.done.more &&
    tallies.open.n + tallies.done.n > 0
      ? tallies.done.n / (tallies.open.n + tallies.done.n)
      : null;
  const origins = [
    { kind: "own_project" as const, label: t("dashboard.originsOwn"), q: own },
    { kind: "external" as const, label: t("dashboard.originsExternal"), q: external },
    { kind: "unknown" as const, label: t("dashboard.originsUnknown"), q: unknown },
  ];
  const originTallies = origins.map((o) => tally(o.q.data));
  const originsReady = originTallies.every(Boolean);
  const today = new Date().toLocaleDateString(locale, {
    weekday: "long",
    day: "numeric",
    month: "long",
  });

  const canInspectOrCreateProject =
    can(membership.role, "inspection.write") || can(membership.role, "project.write");
  const canInspectOrCreateLoad =
    can(membership.role, "inspection.write") || can(membership.role, "load.write");

  const isEmptyOrg =
    openInspections.isSuccess &&
    recentInspections.isSuccess &&
    active.isSuccess &&
    reviewed.isSuccess &&
    recentRuns.isSuccess &&
    openInspections.data.items.length === 0 &&
    recentInspections.data.items.length === 0 &&
    active.data.items.length === 0 &&
    reviewed.data.items.length === 0 &&
    recentRuns.data.items.length === 0;

  return (
    <div className={styles.page}>
      <header className={styles.hero}>
        <RiseTitle text={organization.name} />
        <p className={styles.today}>
          <span className={styles.pulse} aria-hidden="true" />
          {today}
        </p>
      </header>

      <div className={styles.toolbar}>
        <p className={styles.signedIn}>
          <ShieldCheck size={15} aria-hidden="true" />
          <span>
            {localizeOrgKind(organization.kind)} · {t("dashboard.signedInAs")}{" "}
            <strong>{localizeRole(membership.role)}</strong>
          </span>
        </p>
      </div>

      <section aria-labelledby="inspect-today-heading" className={styles.starter}>
        <div className={styles.starterHead}>
          <div>
            <h2 id="inspect-today-heading" className={styles.starterTitle}>
              {t("dashboard.starterHeading")}
            </h2>
            <p className={styles.starterSub}>{t("dashboard.starterSub")}</p>
          </div>
        </div>

        <div className={styles.workflowGrid}>
          <article className={styles.workflowCard} aria-label={t("dashboard.beforeCardAria")}>
            <div className={styles.workflowTop}>
              <span className={`${styles.workflowTag} ${styles.tagSky}`}>
                <Building2 size={15} aria-hidden="true" />
                {t("dashboard.workflowBefore")}
              </span>
            </div>
            <h3>{t("dashboard.beforeCardTitle")}</h3>
            <p>{t("dashboard.beforeCardBody")}</p>
            <div className={styles.workflowFoot}>
              {canInspectOrCreateProject ? (
                <Link
                  to={`${base}/start?type=before_demolition`}
                  className={`${styles.action} ${styles.actionInk}`}
                >
                  {t("dashboard.startBeforeBtn")}
                  <ArrowRight size={15} aria-hidden="true" />
                </Link>
              ) : (
                <Link to={`${base}/projects`} className={styles.action}>
                  {t("dashboard.browseProjectsBtn")}
                </Link>
              )}
            </div>
          </article>

          <article className={styles.workflowCard} aria-label={t("dashboard.afterCardAria")}>
            <div className={styles.workflowTop}>
              <span className={`${styles.workflowTag} ${styles.tagMint}`}>
                <Truck size={15} aria-hidden="true" />
                {t("dashboard.workflowAfter")}
              </span>
            </div>
            <h3>{t("dashboard.afterCardTitle")}</h3>
            <p>{t("dashboard.afterCardBody")}</p>
            <div className={styles.workflowFoot}>
              {canInspectOrCreateLoad ? (
                <Link
                  to={`${base}/start?type=after_demolition`}
                  className={`${styles.action} ${styles.actionInk}`}
                >
                  {t("dashboard.startAfterBtn")}
                  <ArrowRight size={15} aria-hidden="true" />
                </Link>
              ) : (
                <Link to={`${base}/loads`} className={styles.action}>
                  {t("dashboard.browseLoadsBtn")}
                </Link>
              )}
            </div>
          </article>
        </div>

        <QuickActions base={base} role={membership.role} />
      </section>

      {isEmptyOrg ? (
        <section aria-label={t("dashboard.gettingStartedAria")} className={styles.guide}>
          <header className={styles.paneHead}>
            <h2>{t("dashboard.gettingStartedTitle")}</h2>
            <span className={styles.paneNote}>{t("dashboard.gettingStartedEmpty")}</span>
          </header>
          <ol className={styles.steps}>
            <li>
              <strong>{t("dashboard.step1Title")}</strong>
              <span>{t("dashboard.step1Body")}</span>
            </li>
            <li>
              <strong>{t("dashboard.step2Title")}</strong>
              <span>{t("dashboard.step2Body")}</span>
            </li>
            <li>
              <strong>{t("dashboard.step3Title")}</strong>
              <span>{t("dashboard.step3Body")}</span>
            </li>
          </ol>
        </section>
      ) : null}

      <div className={styles.lists}>
        <h2 className={styles.listsTitle}>{t("dashboard.recentActivityHeading")}</h2>
        <div className={styles.panels}>
          <DashboardPanel
            title={t("dashboard.panelOpenTitle")}
            query={openInspections}
            empty={t("dashboard.panelOpenEmpty")}
            viewAll={{ to: `${base}/inspections?status=open`, label: t("dashboard.panelOpenLink") }}
            rowKey={(i) => i.id}
            renderRow={(i) => <InspectionRow base={base} inspection={i} />}
          />
          <DashboardPanel
            title={t("dashboard.panelProjectsTitle")}
            query={active}
            empty={t("dashboard.panelProjectsEmpty")}
            viewAll={{
              to: `${base}/projects?status=active`,
              label: t("dashboard.panelProjectsLink"),
            }}
            rowKey={(p) => p.id}
            renderRow={(p) => <ProjectRow base={base} project={p} />}
          />
          <DashboardPanel
            title={t("dashboard.panelInspectionsTitle")}
            query={recentInspections}
            empty={t("dashboard.panelInspectionsEmpty")}
            viewAll={{ to: `${base}/inspections`, label: t("dashboard.panelInspectionsLink") }}
            rowKey={(i) => i.id}
            renderRow={(i) => <InspectionRow base={base} inspection={i} />}
          />
          <DashboardPanel
            title={t("dashboard.panelLoadsTitle")}
            query={reviewed}
            empty={t("dashboard.panelLoadsEmpty")}
            viewAll={{ to: `${base}/loads?status=reviewed`, label: t("dashboard.panelLoadsLink") }}
            rowKey={(l) => l.id}
            renderRow={(l) => <LoadRow base={base} load={l} />}
          />
        </div>

        <section className={styles.runs} aria-label={t("dashboard.recentRunsTitle")}>
          <header className={styles.paneHead}>
            <h2>{t("dashboard.recentRunsTitle")}</h2>
            <span className={styles.paneNote}>
              {t("dashboard.recentRunsSub", { count: DASHBOARD_LIMIT })}
            </span>
          </header>
          <RecentModelRuns runs={recentRuns} base={base} />
        </section>
      </div>

      <section aria-label={t("dashboard.analyticsAria")} className={styles.analyticsWrap}>
        <div className={styles.analyticsHead}>
          <h2 className={styles.listsTitle}>{t("dashboard.sectionOverviewTitle")}</h2>
          <span className={styles.paneNote}>
            {t("dashboard.analyticsNote", { limit: COUNT_LIMIT })}
          </span>
        </div>

        <div className={styles.analyticsBody}>
          <section aria-label={t("dashboard.keyFiguresAria")} className={styles.tiles}>
            <Tile
              tone="sky"
              i={0}
              title={t("dashboard.tileWaitingTitle")}
              note={t("dashboard.tileWaitingNote")}
              value={tallies.reviewed}
              failed={reviewed.isError}
              sub={t("dashboard.tileWaitingSub", {
                received: tallyText(tallies.received),
                inspecting: tallyText(tallies.inspecting),
              })}
              more={{ to: `${base}/loads?status=reviewed`, label: t("dashboard.tileWaitingLink") }}
            >
              <MiniBars
                values={[
                  tallies.received?.n ?? 0,
                  tallies.inspecting?.n ?? 0,
                  tallies.reviewed?.n ?? 0,
                ]}
              />
            </Tile>
            <Tile
              tone="mint"
              i={1}
              title={t("dashboard.tileOpenInspectionsTitle")}
              note={t("dashboard.tileOpenInspectionsNote")}
              value={tallies.open}
              failed={openInspections.isError}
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
              failed={active.isError}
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
                values={[
                  tallies.planned?.n ?? 0,
                  tallies.completed?.n ?? 0,
                  tallies.active?.n ?? 0,
                ]}
              />
            </Tile>
            <Tile
              tone="coral"
              i={3}
              title={t("dashboard.tileReceived28Title")}
              note={t("dashboard.tileReceived28Note")}
              value={series?.last28}
              failed={timeline.isError}
              sub={t("dashboard.tileReceived28Sub")}
              more={{ to: `${base}/loads`, label: t("dashboard.tileReceived28Link") }}
            >
              {series ? <Spark values={series.weeks.map((w) => w.count)} /> : null}
            </Tile>
          </section>

          <div className={styles.board}>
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

            <section
              className={`${styles.pane} ${styles.span8}`}
              aria-label={t("dashboard.weeklyTitle")}
            >
              <header className={styles.paneHead}>
                <h2>{t("dashboard.weeklyTitle")}</h2>
                <span className={styles.paneNote}>
                  {series
                    ? series.partial
                      ? t("dashboard.weeklySummaryPartial", {
                          count: formatNumber(series.weeks.reduce((s, w) => s + w.count, 0)),
                          weeks: WEEKS,
                        })
                      : t("dashboard.weeklySummaryExact", {
                          count: formatNumber(series.weeks.reduce((s, w) => s + w.count, 0)),
                          weeks: WEEKS,
                        })
                    : t("dashboard.weeklyFallback", { weeks: WEEKS })}
                </span>
              </header>
              {timeline.isPending ? (
                <LoadingState />
              ) : timeline.isError ? (
                <p className={styles.quiet}>{t("dashboard.weeklyLoadError")}</p>
              ) : series ? (
                <WeeklyColumns weeks={series.weeks} />
              ) : null}
            </section>

            <section
              className={`${styles.pane} ${styles.span7}`}
              aria-label={t("dashboard.heatmapTitle")}
            >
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
              {series ? (
                <Heatmap cells={series.cells} />
              ) : timeline.isError ? (
                <p className={styles.quiet}>{t("dashboard.weeklyLoadError")}</p>
              ) : (
                <LoadingState />
              )}
            </section>

            <section
              className={`${styles.pane} ${styles.span5}`}
              aria-label={t("dashboard.originsTitle")}
            >
              <header className={styles.paneHead}>
                <h2>{t("dashboard.originsTitle")}</h2>
                <span className={styles.paneNote}>{t("dashboard.originsNote")}</span>
              </header>
              {origins.some((o) => o.q.isError) ? (
                <p className={styles.quiet}>{t("dashboard.originsError")}</p>
              ) : originsReady ? (
                <Donut
                  total={(() => {
                    const n = originTallies.reduce((a, x) => a + x!.n, 0);
                    return `${formatNumber(n)}${originTallies.some((x) => x!.more) ? "+" : ""}`;
                  })()}
                  exact={originTallies.every((x) => !x!.more)}
                  parts={origins.map((o, i) => ({
                    label: o.label,
                    value: originTallies[i]!.n,
                    text: tallyText(originTallies[i]),
                    colour: ORIGIN_COLOURS[o.kind],
                  }))}
                />
              ) : (
                <LoadingState />
              )}
            </section>
          </div>
        </div>
      </section>
    </div>
  );
}
