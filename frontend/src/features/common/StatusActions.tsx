import { Button } from "../../components/Button";
import { useI18n } from "../../i18n/I18nProvider";

import { ActionError } from "./ui";
import styles from "./common.module.css";

/** One button per move the backend's state machine allows. Nothing for a terminal state. */
export function StatusActions({
  states,
  onMove,
  busy,
  error,
  verb,
  variant = (s) => (s === "rejected" || s === "archived" ? "danger" : "secondary"),
}: {
  states: readonly string[];
  onMove: (next: string) => void;
  busy: boolean;
  error: unknown;
  verb?: string;
  variant?: (state: string) => "secondary" | "danger";
}) {
  const { localizeStatus, t } = useI18n();
  if (states.length === 0) return null;
  const actionVerb = verb ?? t("nav.markAs");
  return (
    <div>
      <div className={styles.row} role="group" aria-label={t("nav.statusActionsAria")}>
        {states.map((s) => (
          <Button key={s} variant={variant(s)} busy={busy} onClick={() => onMove(s)}>
            {actionVerb} {localizeStatus(s)}
          </Button>
        ))}
      </div>
      <ActionError error={error} />
    </div>
  );
}
