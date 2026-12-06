import type { ReactNode } from "react";
import { Link } from "react-router";

import { ErrorState, LoadingState } from "../../components/States";
import { useI18n } from "../../i18n/I18nProvider";

import styles from "./DashboardPage.module.css";
import { DASHBOARD_LIMIT } from "./queries";

interface ListQuery<T> {
  isPending: boolean;
  isError: boolean;
  error: unknown;
  data: { items: T[]; next_cursor: string | null } | undefined;
  refetch: () => unknown;
}

/**
 * One dashboard list: the newest rows of a list endpoint, with its own loading, empty and
 * error states. It never claims a total, because the API does not return one.
 */
export function DashboardPanel<T>({
  title,
  query,
  empty,
  viewAll,
  rowKey,
  renderRow,
}: {
  title: string;
  query: ListQuery<T>;
  empty: string;
  viewAll: { to: string; label: string };
  rowKey: (row: T) => string;
  renderRow: (row: T) => ReactNode;
}) {
  const { t } = useI18n();
  let body: ReactNode;
  if (query.isPending) body = <LoadingState />;
  else if (query.isError || !query.data) {
    body = <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  } else if (query.data.items.length === 0) {
    body = <p className={styles.empty}>{empty}</p>;
  } else {
    const all = query.data.items;
    const items = all.slice(0, DASHBOARD_LIMIT);
    const more = all.length > DASHBOARD_LIMIT || query.data.next_cursor !== null;
    body = (
      <>
        <ul className={styles.list}>
          {items.map((row) => (
            <li key={rowKey(row)}>{renderRow(row)}</li>
          ))}
        </ul>
        <p className={styles.count}>
          {more
            ? t("dashboard.panelShowingRecent", { count: DASHBOARD_LIMIT })
            : t("dashboard.panelShowingAll", { count: items.length })}
        </p>
      </>
    );
  }

  return (
    <section className={styles.panel} aria-label={title}>
      <header className={styles.panelHead}>
        <h3>{title}</h3>
        <Link to={viewAll.to} className={styles.viewAll}>
          {viewAll.label}
        </Link>
      </header>
      {body}
    </section>
  );
}

/** One row of a panel: a link to the record, a line of metadata, and a status on the right. */
export function PanelRow({
  to,
  title,
  meta,
  status,
}: {
  to: string;
  title: string;
  meta: ReactNode;
  status?: ReactNode;
}) {
  return (
    <div className={styles.row}>
      <div className={styles.rowMain}>
        <Link to={to}>{title}</Link>
        <span className={styles.meta}>{meta}</span>
      </div>
      {status ? <div className={styles.rowStatus}>{status}</div> : null}
    </div>
  );
}
