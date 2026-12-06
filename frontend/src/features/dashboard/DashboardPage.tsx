import { lazy, Suspense, useEffect, useState, type CSSProperties } from "react";
import { Link } from "react-router";
import { ArrowRight, Plus, ShieldCheck, Truck } from "lucide-react";

import type { Inspection, Load, Project, Role } from "../../api/types";
import { StatusBadge } from "../../components/Badge";
import { DataTable } from "../../components/DataTable";
import { SourceBadge } from "../../components/MockBadge";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import { useI18n } from "../../i18n/I18nProvider";
import { can, type Permission } from "../../lib/permissions";
import { sentence } from "../../lib/lifecycle";
import { useOrg } from "../organizations/OrgContext";

import chartStyles from "./DashboardCharts.module.css";
import { DashboardPanel, PanelRow } from "./DashboardPanel";
import styles from "./DashboardPage.module.css";
import {
  COUNT_LIMIT,
  DASHBOARD_LIMIT,
  tally,
  useInspectionsByStatus,
  useLoadsByStatus,
  useProjectsByStatus,
  useRecentInspections,
  useRecentModelRuns,
} from "./queries";

const LazyDashboardAnalytics = lazy(async () => ({
  default: (await import("./DashboardAnalytics")).DashboardAnalytics,
}));

function RiseTitle({ text }: { text: string }) {
  let n = 0;
  const words = text.split(" ");
  return (
    <h1 aria-label={text} className={chartStyles.rise}>
      {words.map((w, wi) => (
        <span key={`${wi}-${w}`} aria-hidden="true" className={chartStyles.word}>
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

function AnalyticsPlaceholder() {
  const { t } = useI18n();
  return (
    <div className={styles.analyticsBody}>
      <section aria-label={t("dashboard.keyFiguresAria")} className={styles.tiles}>
        {[styles.sky, styles.mint, styles.lemon, styles.coral].map((tone, i) => (
          <article key={i} className={`${styles.tile} ${tone}`}>
            <LoadingState />
          </article>
        ))}
      </section>
      <div className={styles.board}>
        {[styles.span4, styles.span8, styles.span7, styles.span5].map((span, i) => (
          <section key={i} className={`${styles.pane} ${span}`}>
            <LoadingState />
          </section>
        ))}
      </div>
    </div>
  );
}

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

function QuickActions({
  base,
  role,
  hasInspections,
}: {
  base: string;
  role: Role;
  hasInspections: boolean;
}) {
  const { t } = useI18n();
  const actions = QUICK_ACTIONS.filter(
    (a) => can(role, a.needs) && (hasInspections || a.to !== "inspections?status=open"),
  );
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

export function DashboardPage() {
  const { orgId, organization, membership } = useOrg();
  const { t, locale, localizeOrgKind, localizeRole } = useI18n();
  const base = `/orgs/${orgId}`;
  const [analyticsReady, setAnalyticsReady] = useState(false);

  useEffect(() => {
    const raf = requestAnimationFrame(() => setAnalyticsReady(true));
    return () => cancelAnimationFrame(raf);
  }, []);

  // Prioritise essential above-the-fold activity panels on first paint.
  const openInspections = useInspectionsByStatus(orgId, "open");
  const recentInspections = useRecentInspections(orgId);
  const active = useProjectsByStatus(orgId, "active");
  const reviewed = useLoadsByStatus(orgId, "reviewed");
  const recentRuns = useRecentModelRuns(orgId);

  const openTally = tally(openInspections.data);
  const reviewedTally = tally(reviewed.data);
  const activeTally = tally(active.data);

  const today = new Date().toLocaleDateString(locale, {
    weekday: "long",
    day: "numeric",
    month: "long",
  });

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

        <QuickActions
          base={base}
          role={membership.role}
          hasInspections={
            (recentInspections.data?.items.length ?? 0) > 0 ||
            (openInspections.data?.items.length ?? 0) > 0
          }
        />
      </section>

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

      <section aria-label={t("dashboard.analyticsAria")} className={styles.analyticsWrap}>
        <div className={styles.analyticsHead}>
          <h2 className={styles.listsTitle}>{t("dashboard.sectionOverviewTitle")}</h2>
          <span className={styles.paneNote}>
            {t("dashboard.analyticsNote", { limit: COUNT_LIMIT })}
          </span>
        </div>

        {analyticsReady ? (
          <Suspense fallback={<AnalyticsPlaceholder />}>
            <LazyDashboardAnalytics
              orgId={orgId}
              base={base}
              openTally={openTally}
              openFailed={openInspections.isError}
              reviewedTally={reviewedTally}
              reviewedFailed={reviewed.isError}
              activeTally={activeTally}
              activeFailed={active.isError}
            />
          </Suspense>
        ) : (
          <AnalyticsPlaceholder />
        )}
      </section>
    </div>
  );
}
