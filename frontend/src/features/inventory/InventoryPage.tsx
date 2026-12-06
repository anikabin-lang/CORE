import { useState, type ReactNode } from "react";
import { Link } from "react-router";

import type { Building, Project, Survey } from "../../api/types";
import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import { useI18n } from "../../i18n/I18nProvider";
import { PageHeader, Section } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";
import { useBuildings, useProjects } from "../projects/queries";
import { useSurveys } from "../surveys/queries";

import styles from "./inventory.module.css";

interface PagedList<T> {
  isPending: boolean;
  isError: boolean;
  error: unknown;
  refetch: () => unknown;
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  fetchNextPage: () => unknown;
  data?: { pages: { items: T[] }[] } | undefined;
}

/** A list of one level of the tree, with its loading, error, empty and "Load more" states. */
function Level<T extends { id: string }>({
  query,
  label,
  empty,
  row,
}: {
  query: PagedList<T>;
  label: string;
  empty: string;
  row: (item: T) => ReactNode;
}) {
  const { t } = useI18n();
  if (query.isPending) {
    return <LoadingState label={t("inventory.loadingLabel", { label: label.toLowerCase() })} />;
  }
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const items = query.data?.pages.flatMap((p) => p.items) ?? [];
  if (items.length === 0) return <p className={styles.notice}>{empty}</p>;
  return (
    <>
      <ul className={styles.tree} aria-label={label}>
        {items.map((item) => (
          <li key={item.id}>{row(item)}</li>
        ))}
      </ul>
      {query.hasNextPage ? (
        <Button
          variant="secondary"
          busy={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          {t("common.loadMore")}
        </Button>
      ) : null}
    </>
  );
}

/** A row that loads its children only when a person opens it. */
function Expandable({
  name,
  title,
  meta,
  noun,
  children,
}: {
  name: string;
  title: ReactNode;
  meta: ReactNode;
  noun: string;
  children: () => ReactNode;
}) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  return (
    <>
      <div className={styles.treeRow}>
        <span className={styles.choiceText}>{title}</span>
        {meta}
        <button
          type="button"
          className={styles.disclosure}
          aria-expanded={open}
          aria-label={t("inventory.toggleNounAria", {
            action: open ? t("inventory.actionHide") : t("inventory.actionShow"),
            noun,
            name,
          })}
          onClick={() => setOpen((o) => !o)}
        >
          {open ? t("inventory.hideNoun", { noun }) : t("inventory.showNoun", { noun })}
        </button>
      </div>
      {open ? <div className={styles.treeChildren}>{children()}</div> : null}
    </>
  );
}

function BuildingSurveys({ building }: { building: Building }) {
  const { orgId } = useOrg();
  const { t, formatDate } = useI18n();
  const surveys = useSurveys(orgId, building.id);
  const surveyName = (s: Survey) => {
    const who = s.surveyor_name
      ? t("inventory.surveyByNamed", { name: s.surveyor_name })
      : t("inventory.surveyByNone");
    const when = s.started_on
      ? t("inventory.surveyStartedSuffix", { date: formatDate(s.started_on) })
      : "";
    return t("inventory.surveyRowTitle", { who, when });
  };
  return (
    <Level
      query={surveys}
      label={t("inventory.surveysOf", { name: building.name })}
      empty={t("inventory.noSurveysBuilding")}
      row={(s) => (
        <div className={styles.treeRow}>
          <span>{surveyName(s)}</span>
          <StatusBadge status={s.status} />
          <Link
            className={styles.tapLink}
            to={`/orgs/${orgId}/surveys/${s.id}#inventory`}
            aria-label={t("inventory.openInventoryAria", { name: surveyName(s) })}
          >
            {t("inventory.openInventoryBtn")}
          </Link>
        </div>
      )}
    />
  );
}

function ProjectBuildings({ project }: { project: Project }) {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const buildings = useBuildings(orgId, project.id);
  return (
    <Level
      query={buildings}
      label={t("inventory.buildingsOf", { name: project.name })}
      empty={t("inventory.noBuildingsProject")}
      row={(b) => (
        <Expandable
          name={b.name}
          title={<Link to={`/orgs/${orgId}/buildings/${b.id}`}>{b.name}</Link>}
          meta={null}
          noun={t("inventory.surveysNoun")}
        >
          {() => <BuildingSurveys building={b} />}
        </Expandable>
      )}
    />
  );
}

/**
 * ``/orgs/:orgId/inventory``. The API keeps inventory per pre-demolition survey and has no
 * organisation-wide inventory or survey list, so this page shows no totals: it explains
 * where inventory lives and opens the path project → building → survey on demand.
 */
export function InventoryPage() {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const projects = useProjects(orgId, {});
  return (
    <>
      <PageHeader
        eyebrow={t("inventory.hubEyebrow")}
        title={t("inventory.title")}
        description={t("inventory.hubDescription")}
      />
      <ol className={styles.hubSteps} aria-label={t("inventory.hubStepsAria")}>
        <li>{t("inventory.hubStep1")}</li>
        <li>{t("inventory.hubStep2")}</li>
        <li>{t("inventory.hubStep3")}</li>
        <li>{t("inventory.hubStep4")}</li>
      </ol>
      <Section title={t("projects.title")} note={t("inventory.hubProjectsNote")}>
        {projects.isPending || projects.isError ? (
          <Level query={projects} label={t("projects.title")} empty="" row={() => null} />
        ) : projects.data.pages.every((p) => p.items.length === 0) ? (
          <EmptyState
            title={t("inventory.noProjectsYet")}
            action={<Link to={`/orgs/${orgId}/projects`}>{t("inventory.goToProjects")}</Link>}
          >
            {t("inventory.noProjectsDesc")}
          </EmptyState>
        ) : (
          <Level
            query={projects}
            label={t("projects.title")}
            empty=""
            row={(p) => (
              <Expandable
                name={p.name}
                title={<Link to={`/orgs/${orgId}/projects/${p.id}`}>{p.name}</Link>}
                meta={<StatusBadge status={p.status} />}
                noun={t("inventory.buildingsNoun")}
              >
                {() => <ProjectBuildings project={p} />}
              </Expandable>
            )}
          />
        )}
      </Section>
    </>
  );
}
