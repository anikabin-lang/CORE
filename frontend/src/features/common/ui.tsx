import type { UseInfiniteQueryResult, InfiniteData } from "@tanstack/react-query";
import type { ReactNode } from "react";
import type { FieldValues, Path, UseFormSetError } from "react-hook-form";
import { Link } from "react-router";

import { describeError, isApiError } from "../../api/problem";
import { Button } from "../../components/Button";
import { DataTable, type Column } from "../../components/DataTable";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import { useI18n } from "../../i18n/I18nProvider";

import styles from "./common.module.css";

export interface Crumb {
  label: string;
  to?: string;
}

export function Breadcrumbs({ items }: { items: Crumb[] }) {
  const { t } = useI18n();
  return (
    <nav aria-label={t("common.breadcrumb")} className={styles.crumbs}>
      <ol>
        {items.map((item, i) => (
          <li key={`${i}-${item.label}`}>
            {item.to ? (
              <Link to={item.to}>{item.label}</Link>
            ) : (
              <span aria-current="page">{item.label}</span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}

/**
 * The top of every workspace page: what kind of record this is (eyebrow), its name,
 * its status, a one-line explanation, and the actions that apply to it.
 */
export function PageHeader({
  title,
  eyebrow,
  badges,
  actions,
  description,
}: {
  title: string;
  eyebrow?: string;
  badges?: ReactNode;
  actions?: ReactNode;
  description?: ReactNode;
}) {
  return (
    <header className={styles.header}>
      <div className={styles.headline}>
        {eyebrow ? <p className={styles.eyebrow}>{eyebrow}</p> : null}
        <div className={styles.titleRow}>
          <h1>{title}</h1>
          {badges ? <div className={styles.badges}>{badges}</div> : null}
        </div>
        {description ? <p className={styles.description}>{description}</p> : null}
      </div>
      {actions ? <div className={styles.actions}>{actions}</div> : null}
    </header>
  );
}

/** A titled block of a page. ``actions`` sit at the right of its heading. */
export function Section({
  title,
  children,
  note,
  actions,
}: {
  title: string;
  children: ReactNode;
  note?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <section className={styles.section} aria-label={title}>
      <div className={styles.sectionHead}>
        <h2>{title}</h2>
        {actions ? <div className={styles.sectionActions}>{actions}</div> : null}
      </div>
      {note ? <p className={styles.note}>{note}</p> : null}
      {children}
    </section>
  );
}

/** Label / value pairs. Pass ``null`` values to show a dash. */
export function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className={styles.facts}>
      {rows.map(([term, value]) => (
        <div key={term}>
          <dt>{term}</dt>
          <dd>{value === null || value === undefined || value === "" ? "—" : value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** A server problem (conflict, validation, permission) shown where the action was taken. */
export function ActionError({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p role="alert" className={styles.actionError}>
      {describeError(error)}
    </p>
  );
}

/**
 * Put a server validation problem on the matching form fields. Returns the message
 * for anything that has no field of its own (conflicts, unknown paths).
 */
export function applyServerError<T extends FieldValues>(
  error: unknown,
  setError: UseFormSetError<T>,
  fields: readonly string[],
  rename: (field: string) => string = (f) => f,
): string {
  if (!isApiError(error)) return describeError(error);
  const rest: string[] = [];
  for (const e of error.fieldErrors) {
    const field = rename(e.field);
    if (fields.includes(field)) setError(field as Path<T>, { message: e.message });
    else rest.push(`${e.field}: ${e.message}`);
  }
  if (error.fieldErrors.length === 0) return describeError(error);
  return rest.join(". ");
}

export function FormError({ message }: { message: string | null }) {
  return message ? (
    <p role="alert" className={styles.actionError}>
      {message}
    </p>
  ) : null;
}

/** A row of compact list filters. */
export function Filters({ children }: { children: ReactNode }) {
  return <div className={styles.filters}>{children}</div>;
}

export function FormGrid({ children }: { children: ReactNode }) {
  return <div className={styles.grid}>{children}</div>;
}

export function FormCard({
  title,
  onSubmit,
  children,
  submit,
  busy,
  onCancel,
}: {
  title: string;
  onSubmit: (e: React.FormEvent<HTMLFormElement>) => void;
  children: ReactNode;
  submit: string;
  busy: boolean;
  onCancel?: () => void;
}) {
  const { t } = useI18n();
  return (
    <form className={styles.card} onSubmit={onSubmit} aria-label={title} noValidate>
      <h2>{title}</h2>
      {children}
      <div className={styles.row}>
        <Button type="submit" busy={busy}>
          {submit}
        </Button>
        {onCancel ? (
          <Button variant="secondary" onClick={onCancel}>
            {t("common.cancel")}
          </Button>
        ) : null}
      </div>
    </form>
  );
}

interface PagedResult<T> {
  items: T[];
  next_cursor: string | null;
}

/** A cursor-paged table with loading, empty, error and "Load more" states. */
export function PagedTable<T>({
  query,
  caption,
  columns,
  rowKey,
  empty,
}: {
  query: UseInfiniteQueryResult<InfiniteData<PagedResult<T>>>;
  caption: string;
  columns: Column<T>[];
  rowKey: (row: T) => string;
  empty: { title: string; text?: string };
}) {
  const { t } = useI18n();
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const rows = query.data.pages.flatMap((p) => p.items);
  if (rows.length === 0) return <EmptyState title={empty.title}>{empty.text}</EmptyState>;
  return (
    <>
      <DataTable caption={caption} columns={columns} rows={rows} rowKey={rowKey} />
      {query.hasNextPage ? (
        <div className={styles.more}>
          <Button
            variant="secondary"
            busy={query.isFetchingNextPage}
            onClick={() => void query.fetchNextPage()}
          >
            {t("common.loadMore")}
          </Button>
        </div>
      ) : null}
    </>
  );
}

/** Shows a detail query's loading and error states; renders ``children`` once there is data. */
export function Loaded<T>({
  query,
  children,
}: {
  query: {
    isPending: boolean;
    isError: boolean;
    error: unknown;
    data: T | undefined;
    refetch: () => unknown;
  };
  children: (data: T) => ReactNode;
}) {
  if (query.isPending) return <LoadingState />;
  if (query.isError || query.data === undefined) {
    return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  }
  return <>{children(query.data)}</>;
}
