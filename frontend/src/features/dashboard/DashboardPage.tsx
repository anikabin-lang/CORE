import type { ReactNode } from "react";
import { Link } from "react-router";
import { ArrowRight, Clock, Info, Plus } from "lucide-react";

import type { Inspection, Load, Project, Role } from "../../api/types";
import { StatusBadge } from "../../components/Badge";
import { DataTable } from "../../components/DataTable";
import { SourceBadge } from "../../components/MockBadge";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import { can, type Permission } from "../../lib/permissions";
import { label, sentence } from "../../lib/lifecycle";
import { date, dateTime } from "../common/format";
import { roleLabel } from "../members/roles";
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
  useRecentModelRuns,
  weekStart,
  type Tally,
  type Timeline,
} from "./queries";

interface QuickAction {
  to: string;
  label: string;
  hint: string;
  needs: Permission;
}

const QUICK_ACTIONS: QuickAction[] = [
  { to: "loads", label: "Log an incoming load", hint: "Loads", needs: "load.write" },
  {
    to: "inspections",
    label: "Continue an inspection",
    hint: "Inspections",
    needs: "inspection.write",
  },
  { to: "sites", label: "Add a site", hint: "Sites", needs: "site.write" },
  { to: "projects", label: "Start a project", hint: "Projects", needs: "project.write" },
  { to: "members", label: "Invite a member", hint: "Members", needs: "members.manage" },
];

function QuickActions({ base, role }: { base: string; role: Role }) {
  const actions = QUICK_ACTIONS.filter((a) => can(role, a.needs));
  return (
    <section aria-label="Quick actions" className={styles.quick}>
      {actions.length === 0 ? (
        <p className={styles.readOnly}>
          Your role is read-only. Use the tabs to browse sites, projects, loads and inspections.
        </p>
      ) : (
        <ul className={styles.actions}>
          {actions.map((a, i) => (
            <li key={a.to}>
              <Link
                to={`${base}/${a.to}`}
                className={`${styles.action} ${i === 0 ? styles.actionInk : ""}`}
                title={a.hint}
              >
                {i === 0 ? <Plus size={16} aria-hidden="true" /> : null}
                {a.label}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

const loadOrigin = (load: Load): string =>
  load.origin.org_name ?? load.origin.declared_by ?? label(load.origin.kind);

function LoadRow({ base, load }: { base: string; load: Load }) {
  return (
    <PanelRow
      to={`${base}/loads/${load.id}`}
      title={load.reference}
      meta={`${loadOrigin(load)} · received ${dateTime(load.received_at)}`}
      status={<StatusBadge status={load.status} />}
    />
  );
}

function InspectionRow({ base, inspection }: { base: string; inspection: Inspection }) {
  const where = [inspection.zone_or_room, inspection.level, inspection.location_note]
    .filter(Boolean)
    .join(", ");
  return (
    <PanelRow
      to={`${base}/inspections/${inspection.id}`}
      title={`${label(inspection.context)} inspection`}
      meta={`${where || "No location noted"} · opened ${dateTime(inspection.created_at)}`}
      status={<StatusBadge status={inspection.status} />}
    />
  );
}

function ProjectRow({ base, project }: { base: string; project: Project }) {
  const meta = [
    project.reference,
    project.start_date ? `started ${date(project.start_date)}` : "no start date",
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

function RecentModelRuns({ orgId, base }: { orgId: string; base: string }) {
  const runs = useRecentModelRuns(orgId);
  if (runs.isPending) return <LoadingState />;
  if (runs.isError) return <ErrorState error={runs.error} onRetry={() => void runs.refetch()} />;
  if (runs.data.items.length === 0) {
    return (
      <EmptyState title="No model runs yet">Runs started on an inspection appear here.</EmptyState>
    );
  }
  return (
    <DataTable
      caption="Recent model runs"
      rows={runs.data.items}
      rowKey={(run) => run.id}
      columns={[
        { header: "Context", cell: (run) => label(run.context) },
        { header: "Status", cell: (run) => <StatusBadge status={run.status} /> },
        { header: "Queued", cell: (run) => dateTime(run.queued_at) },
        {
          header: "Inspection",
          cell: (run) => <Link to={`${base}/inspections/${run.inspection_id}`}>Open</Link>,
        },
        { header: "Source", cell: (run) => <SourceBadge source={run.source} /> },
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
          <p className={styles.tileSub}>{failed ? "Could not be counted" : sub}</p>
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
function acceptance(acc: Tally | undefined, rej: Tally | undefined) {
  if (!acc || !rej) return { rate: null, note: "Counting decided loads…" };
  if (acc.more || rej.more) {
    return {
      rate: null,
      note: `More than ${COUNT_LIMIT} loads in one outcome: the rate needs exact counts, so it is not shown.`,
    };
  }
  const decided = acc.n + rej.n;
  if (decided === 0) return { rate: null, note: "No load has been accepted or rejected yet." };
  return {
    rate: acc.n / decided,
    note: `${acc.n} accepted and ${rej.n} rejected, of ${decided} decided ${decided === 1 ? "load" : "loads"}.`,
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
  const base = `/orgs/${orgId}`;

  const received = useLoadsByStatus(orgId, "received");
  const inspecting = useLoadsByStatus(orgId, "inspecting");
  const reviewed = useLoadsByStatus(orgId, "reviewed");
  const accepted = useLoadsByStatus(orgId, "accepted");
  const rejected = useLoadsByStatus(orgId, "rejected");
  const openInspections = useInspectionsByStatus(orgId, "open");
  const doneInspections = useInspectionsByStatus(orgId, "completed");
  const planned = useProjectsByStatus(orgId, "planned");
  const active = useProjectsByStatus(orgId, "active");
  const completed = useProjectsByStatus(orgId, "completed");
  const own = useLoadsByOrigin(orgId, "own_project");
  const external = useLoadsByOrigin(orgId, "external");
  const unknown = useLoadsByOrigin(orgId, "unknown");
  const timeline = useLoadTimeline(orgId);

  const t = {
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
  const gauge = acceptance(t.accepted, t.rejected);
  const ringShare =
    t.open && t.done && !t.open.more && !t.done.more && t.open.n + t.done.n > 0
      ? t.done.n / (t.open.n + t.done.n)
      : null;
  const origins = [
    { kind: "own_project" as const, label: "Our own projects", q: own },
    { kind: "external" as const, label: "External sources", q: external },
    { kind: "unknown" as const, label: "Origin unknown", q: unknown },
  ];
  const originTallies = origins.map((o) => tally(o.q.data));
  const originsReady = originTallies.every(Boolean);
  const today = new Date().toLocaleDateString("en-GB", {
    weekday: "long",
    day: "numeric",
    month: "long",
  });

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
          <Clock size={15} aria-hidden="true" />
          <span>
            {sentence(organization.kind)} · signed in as{" "}
            <strong>{roleLabel(membership.role)}</strong>. Figures are counted from the records
            themselves; a count shown as “{COUNT_LIMIT}+” stopped at the first {COUNT_LIMIT}.
          </span>
        </p>
        <QuickActions base={base} role={membership.role} />
      </div>

      <section aria-label="Key figures" className={styles.tiles}>
        <Tile
          tone="sky"
          i={0}
          title="Loads awaiting a decision"
          note="Loads whose inspection is reviewed: they need an accept or reject decision."
          value={t.reviewed}
          failed={reviewed.isError}
          sub={`${tallyText(t.received)} received · ${tallyText(t.inspecting)} inspecting`}
          more={{ to: `${base}/loads?status=reviewed`, label: "Decide on loads" }}
        >
          <MiniBars values={[t.received?.n ?? 0, t.inspecting?.n ?? 0, t.reviewed?.n ?? 0]} />
        </Tile>
        <Tile
          tone="mint"
          i={1}
          title="Open inspections"
          note="Inspections that are still open. The ring is the share already completed."
          value={t.open}
          failed={openInspections.isError}
          sub={`${tallyText(t.done)} completed`}
          more={{ to: `${base}/inspections?status=open`, label: "Continue inspecting" }}
        >
          {ringShare !== null ? <MiniRing share={ringShare} /> : null}
        </Tile>
        <Tile
          tone="lemon"
          i={2}
          title="Active projects"
          note="Projects in progress, next to the planned and completed ones."
          value={t.active}
          failed={active.isError}
          sub={`${tallyText(t.planned)} planned · ${tallyText(t.completed)} completed`}
          more={{ to: `${base}/projects?status=active`, label: "See projects" }}
        >
          <MiniBars values={[t.planned?.n ?? 0, t.completed?.n ?? 0, t.active?.n ?? 0]} />
        </Tile>
        <Tile
          tone="coral"
          i={3}
          title="Loads received, 28 days"
          note="Loads by the date they were received, over the last four weeks."
          value={series?.last28}
          failed={timeline.isError}
          sub={`over the last four weeks`}
          more={{ to: `${base}/loads`, label: "All loads" }}
        >
          {series ? <Spark values={series.weeks.map((w) => w.count)} /> : null}
        </Tile>
      </section>

      <div className={styles.board}>
        <section
          className={`${styles.pane} ${styles.callout} ${styles.span4}`}
          aria-label="Acceptance rate"
        >
          <header className={styles.paneHead}>
            <h2>Acceptance rate</h2>
            <span className={styles.paneNote}>decided loads</span>
          </header>
          <Gauge
            rate={gauge.rate}
            label={
              gauge.rate === null
                ? "Acceptance rate not shown"
                : `${Math.round(gauge.rate * 100)}% of decided loads accepted`
            }
          />
          <p className={styles.calloutNote}>{gauge.note}</p>
          <Link to={`${base}/loads?status=reviewed`} className={styles.calloutLink}>
            Review waiting loads <ArrowRight size={14} aria-hidden="true" />
          </Link>
        </section>

        <section className={`${styles.pane} ${styles.span8}`} aria-label="Loads received per week">
          <header className={styles.paneHead}>
            <h2>Loads received per week</h2>
            <span className={styles.paneNote}>
              {series
                ? `${series.weeks.reduce((s, w) => s + w.count, 0)}${series.partial ? "+" : ""} in the last ${WEEKS} weeks${series.partial ? " · dashed weeks may hold more" : ""}`
                : `last ${WEEKS} weeks`}
            </span>
          </header>
          {timeline.isPending ? (
            <LoadingState />
          ) : timeline.isError ? (
            <p className={styles.quiet}>The load list could not be read.</p>
          ) : series ? (
            <WeeklyColumns weeks={series.weeks} />
          ) : null}
        </section>

        <section className={`${styles.pane} ${styles.span7}`} aria-label="When loads arrive">
          <header className={styles.paneHead}>
            <h2>When loads arrive</h2>
            <span className={styles.paneNote}>
              by day and hour received, last {WEEKS} weeks
              {series?.partial
                ? ` · from the ${timeline.data?.loads.length ?? 0} most recent loads read`
                : ""}
            </span>
          </header>
          {series ? (
            <Heatmap cells={series.cells} />
          ) : timeline.isError ? (
            <p className={styles.quiet}>The load list could not be read.</p>
          ) : (
            <LoadingState />
          )}
        </section>

        <section className={`${styles.pane} ${styles.span5}`} aria-label="Where loads come from">
          <header className={styles.paneHead}>
            <h2>Where loads come from</h2>
            <span className={styles.paneNote}>declared origin, all loads</span>
          </header>
          {origins.some((o) => o.q.isError) ? (
            <p className={styles.quiet}>The origins could not be counted.</p>
          ) : originsReady ? (
            <Donut
              total={(() => {
                const n = originTallies.reduce((a, x) => a + x!.n, 0);
                return `${n.toLocaleString("en-GB")}${originTallies.some((x) => x!.more) ? "+" : ""}`;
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

      <div className={styles.lists}>
        <h2 className={styles.listsTitle}>Needs attention</h2>
        <div className={styles.panels}>
          <DashboardPanel
            title="Loads awaiting a decision"
            query={reviewed}
            empty="No reviewed loads are waiting for a decision."
            viewAll={{ to: `${base}/loads?status=reviewed`, label: "All reviewed loads" }}
            rowKey={(l) => l.id}
            renderRow={(l) => <LoadRow base={base} load={l} />}
          />
          <DashboardPanel
            title="Open inspections"
            query={openInspections}
            empty="No inspections are open."
            viewAll={{ to: `${base}/inspections?status=open`, label: "All open inspections" }}
            rowKey={(i) => i.id}
            renderRow={(i) => <InspectionRow base={base} inspection={i} />}
          />
        </div>

        <h2 className={styles.listsTitle}>In progress</h2>
        <div className={styles.panels}>
          <DashboardPanel
            title="Loads under inspection"
            query={inspecting}
            empty="No loads are being inspected."
            viewAll={{ to: `${base}/loads?status=inspecting`, label: "All loads inspecting" }}
            rowKey={(l) => l.id}
            renderRow={(l) => <LoadRow base={base} load={l} />}
          />
          <DashboardPanel
            title="Active projects"
            query={active}
            empty="No projects are active."
            viewAll={{ to: `${base}/projects?status=active`, label: "All active projects" }}
            rowKey={(p) => p.id}
            renderRow={(p) => <ProjectRow base={base} project={p} />}
          />
        </div>

        <section className={styles.runs} aria-label="Recent model runs">
          <header className={styles.paneHead}>
            <h2>Recent model runs</h2>
            <span className={styles.paneNote}>
              the {DASHBOARD_LIMIT} most recently queued · simulated output is marked as mock
            </span>
          </header>
          <RecentModelRuns orgId={orgId} base={base} />
        </section>
      </div>
    </div>
  );
}
