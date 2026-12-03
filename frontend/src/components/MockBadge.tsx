import { Badge } from "./Badge";

/** True when an API record says its content is simulated (``source = "mock"``). */
export function isMockSource(source: string | null | undefined): boolean {
  return source === "mock";
}

/** The yellow marker for simulated AI output (D-005). It never says "live" or "model". */
export function MockBadge() {
  return (
    <span title="Simulated output from the mock inference service. It is not real model output and not a human review.">
      <Badge tone="mock">MOCK DATA</Badge>
    </span>
  );
}

/** Shows the MOCK DATA badge whenever the record's ``source`` is ``mock``; nothing otherwise. */
export function SourceBadge({ source }: { source: string | null | undefined }) {
  return isMockSource(source) ? <MockBadge /> : null;
}
