import type { ReactNode } from "react";

import { useI18n } from "../i18n/I18nProvider";

import styles from "./Badge.module.css";

export type Tone = "neutral" | "info" | "success" | "warning" | "danger" | "muted" | "mock";

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: Tone }) {
  return (
    <span className={`${styles.badge} ${styles[tone]}`}>
      <span className={styles.text}>{children}</span>
    </span>
  );
}

/**
 * The tone of a lifecycle or processing status. Shared by every page, so the same
 * word always looks the same: done is green, waiting for a person is amber, failed is red.
 */
const TONES: Record<string, Tone> = {
  // in progress / open
  planned: "info",
  draft: "info",
  open: "info",
  active: "info",
  in_progress: "info",
  received: "info",
  queued: "info",
  running: "info",
  pending: "info",
  uploading: "info",
  processing: "info",
  // needs a person
  unreviewed: "muted",
  uncertain: "warning",
  inspecting: "warning",
  reviewed: "warning",
  partially_succeeded: "warning",
  invited: "warning",
  // done
  completed: "success",
  succeeded: "success",
  accepted: "success",
  confirmed: "success",
  ready: "success",
  uploaded: "success",
  // stopped
  rejected: "danger",
  failed: "danger",
  withdrawn: "muted",
  cancelled: "muted",
  voided: "muted",
  void: "muted",
  archived: "muted",
  expired: "muted",
  revoked: "muted",
  deactivated: "muted",
};

export function toneOf(status: string | null | undefined): Tone {
  return (status && TONES[status]) || "neutral";
}

/** A lifecycle status with its shared tone. */
export function StatusBadge({ status }: { status: string | null | undefined }) {
  const { localizeStatus } = useI18n();
  if (!status) return <Badge tone="muted">—</Badge>;
  return <Badge tone={toneOf(status)}>{localizeStatus(status)}</Badge>;
}
