import type { ReactNode } from "react";

import { describeError } from "../api/problem";
import { useI18n } from "../i18n/I18nProvider";

import { Button } from "./Button";
import styles from "./States.module.css";

export function LoadingState({ label }: { label?: string }) {
  const { t } = useI18n();
  return (
    <div role="status" className={`${styles.state} ${styles.loading}`}>
      <span className={styles.bar} aria-hidden="true" />
      {label ?? t("common.loading")}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { t } = useI18n();
  return (
    <div role="alert" className={`${styles.state} ${styles.error}`}>
      <p>{describeError(error)}</p>
      {onRetry ? (
        <Button variant="secondary" onClick={onRetry}>
          {t("common.tryAgain")}
        </Button>
      ) : null}
    </div>
  );
}

export function EmptyState({
  title,
  children,
  action,
}: {
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className={styles.state}>
      <h2>{title}</h2>
      {children ? <p>{children}</p> : null}
      {action ? <div className={styles.actions}>{action}</div> : null}
    </div>
  );
}
