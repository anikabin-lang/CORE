import { useState, type ReactNode } from "react";
import { Link } from "react-router";

import type { Building, Project, Survey } from "../../api/types";
import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import { date } from "../common/format";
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
  if (query.isPending) return <LoadingState label={`Loading ${label.toLowerCase()}…`} />;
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
          Load more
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
          aria-label={`${open ? "Hide" : "Show"} ${noun} of ${name}`}
          onClick={() => setOpen((o) => !o)}
        >
          {open ? `Hide ${noun}` : `Show ${noun}`}
        </button>
      </div>
      {open ? <div className={styles.treeChildren}>{children()}</div> : null}
    </>
  );
}

function surveyName(s: Survey): string {
  const who = s.surveyor_name ? `by ${s.surveyor_name}` : "no surveyor named";
  const when = s.started_on ? `, started ${date(s.started_on)}` : "";
  return `Survey ${who}${when}`;
}

function BuildingSurveys({ building }: { building: Building }) {
  const { orgId } = useOrg();
  const surveys = useSurveys(orgId, building.id);
  return (
    <Level
      query={surveys}
      label={`Surveys of ${building.name}`}
      empty="No pre-demolition surveys for this building yet."
      row={(s) => (
        <div className={styles.treeRow}>
          <span>{surveyName(s)}</span>
          <StatusBadge status={s.status} />
          <Link
            className={styles.tapLink}
            to={`/orgs/${orgId}/surveys/${s.id}#inventory`}
            aria-label={`Open inventory of ${surveyName(s)}`}
          >
            Open inventory
          </Link>
        </div>
      )}
    />
  );
}

function ProjectBuildings({ project }: { project: Project }) {
  const { orgId } = useOrg();
  const buildings = useBuildings(orgId, project.id);
  return (
    <Level
      query={buildings}
      label={`Buildings of ${project.name}`}
      empty="No buildings recorded in this project yet."
      row={(b) => (
        <Expandable
          name={b.name}
          title={<Link to={`/orgs/${orgId}/buildings/${b.id}`}>{b.name}</Link>}
          meta={null}
          noun="surveys"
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
  const projects = useProjects(orgId, {});
  return (
    <>
      <PageHeader
        eyebrow="Component inventory"
        title="Inventory"
        description="Reusable and recoverable components are recorded per pre-demolition survey, from reviewed detections or by hand. Open a survey to see and record its inventory."
      />
      <ol className={styles.hubSteps} aria-label="Where inventory is recorded">
        <li>Choose a demolition project.</li>
        <li>Open one of its buildings.</li>
        <li>Pick the building&apos;s pre-demolition survey.</li>
        <li>Record, confirm or withdraw items in the survey&apos;s inventory.</li>
      </ol>
      <Section
        title="Projects"
        note="Organisation-wide inventory totals are not available yet: the API lists inventory one survey at a time, so no totals are shown here."
      >
        {projects.isPending || projects.isError ? (
          <Level query={projects} label="Projects" empty="" row={() => null} />
        ) : projects.data.pages.every((p) => p.items.length === 0) ? (
          <EmptyState
            title="No projects yet"
            action={<Link to={`/orgs/${orgId}/projects`}>Go to projects</Link>}
          >
            Inventory is recorded in a pre-demolition survey of a building in a project.
          </EmptyState>
        ) : (
          <Level
            query={projects}
            label="Projects"
            empty=""
            row={(p) => (
              <Expandable
                name={p.name}
                title={<Link to={`/orgs/${orgId}/projects/${p.id}`}>{p.name}</Link>}
                meta={<StatusBadge status={p.status} />}
                noun="buildings"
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
