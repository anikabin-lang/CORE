import { useI18n } from "../i18n/I18nProvider";

import { Badge } from "./Badge";

/** True when an API record says its content is simulated (``source = "mock"``). */
export function isMockSource(source: string | null | undefined): boolean {
  return source === "mock";
}

/** The yellow marker for simulated AI output (D-005). It never says "live" or "model". */
export function MockBadge() {
  const { t } = useI18n();
  return (
    <span title={t("review.mockTooltip")}>
      <Badge tone="mock">MOCK DATA</Badge>
    </span>
  );
}

/** Shows the MOCK DATA badge whenever the record's ``source`` is ``mock``; nothing otherwise. */
export function SourceBadge({ source }: { source: string | null | undefined }) {
  return isMockSource(source) ? <MockBadge /> : null;
}
