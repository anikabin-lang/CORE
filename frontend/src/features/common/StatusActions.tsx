import { Button } from "../../components/Button";
import { label } from "../../lib/lifecycle";

import { ActionError } from "./ui";
import styles from "./common.module.css";

/** One button per move the backend's state machine allows. Nothing for a terminal state. */
export function StatusActions({
  states,
  onMove,
  busy,
  error,
  verb = "Mark as",
  variant = (s) => (s === "rejected" || s === "archived" ? "danger" : "secondary"),
}: {
  states: readonly string[];
  onMove: (next: string) => void;
  busy: boolean;
  error: unknown;
  verb?: string;
  variant?: (state: string) => "secondary" | "danger";
}) {
  if (states.length === 0) return null;
  return (
    <div>
      <div className={styles.row} role="group" aria-label="Status actions">
        {states.map((s) => (
          <Button key={s} variant={variant(s)} busy={busy} onClick={() => onMove(s)}>
            {verb} {label(s)}
          </Button>
        ))}
      </div>
      <ActionError error={error} />
    </div>
  );
}
