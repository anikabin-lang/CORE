import { Link } from "react-router";

import { Badge, StatusBadge } from "../../components/Badge";
import { SourceBadge } from "../../components/MockBadge";
import { dateTime } from "../common/format";
import { useMediaItem } from "../media/queries";
import { useOrg } from "../organizations/OrgContext";

import styles from "./inventory.module.css";
import { detectionLabel, usePrediction, type Evidence } from "./queries";
import { person, words } from "./vocabulary";

/** Where a piece of evidence came from: a reviewed prediction, an added review, or a photograph. */
function Provenance({ evidence }: { evidence: Evidence }) {
  const { orgId } = useOrg();
  const prediction = usePrediction(orgId, evidence.prediction_id);
  if (evidence.prediction_id) {
    const p = prediction.data;
    return (
      <>
        <dt>Source</dt>
        <dd>
          <span className={styles.choiceBadges}>
            Reviewed detection
            {p ? <SourceBadge source={p.source} /> : null}
          </span>
        </dd>
        {p ? (
          <>
            <dt>Detected</dt>
            <dd>
              {words(detectionLabel(p))}
              {p.confidence !== null ? ` · ${p.confidence.toFixed(2)}` : null}
            </dd>
            <dt>Review</dt>
            <dd>
              <StatusBadge status={p.review_status} />
            </dd>
            <dt>Model</dt>
            <dd>
              {p.model.name} {p.model.version}
            </dd>
          </>
        ) : prediction.isError ? (
          <>
            <dt>Detection</dt>
            <dd>Could not load the prediction.</dd>
          </>
        ) : null}
      </>
    );
  }
  if (evidence.human_review_id) {
    return (
      <>
        <dt>Source</dt>
        <dd>Component added by a reviewer</dd>
      </>
    );
  }
  return (
    <>
      <dt>Source</dt>
      <dd>Photograph (no detection)</dd>
    </>
  );
}

function EvidenceCard({ evidence }: { evidence: Evidence }) {
  const { orgId, me } = useOrg();
  const media = useMediaItem(orgId, evidence.media_asset_id);
  const m = media.data;
  const name = m?.original_filename ?? `Photograph ${evidence.media_asset_id.slice(0, 8)}`;
  const src = m?.preview_url ?? m?.thumbnail_url ?? null;
  return (
    <li>
      {src ? (
        <img
          className={styles.photo}
          src={src}
          alt={`Evidence photograph ${name}`}
          loading="lazy"
        />
      ) : (
        <div className={styles.noPhoto}>
          {media.isPending ? "Loading photograph…" : "No preview available"}
        </div>
      )}
      <div className={styles.evidenceBody}>
        <span className={styles.choiceBadges}>
          {evidence.role === "primary" ? (
            <Badge tone="info">Primary</Badge>
          ) : (
            <Badge>Supporting</Badge>
          )}
        </span>
        <dl>
          <dt>Photograph</dt>
          <dd>{name}</dd>
          <Provenance evidence={evidence} />
          {m?.inspection_id ? (
            <>
              <dt>Inspection</dt>
              <dd>
                <Link to={`/orgs/${orgId}/inspections/${m.inspection_id}`}>Open inspection</Link>
              </dd>
            </>
          ) : null}
          <dt>Linked</dt>
          <dd>
            {dateTime(evidence.created_at)} · {person(evidence.created_by, me.user.id)}
          </dd>
        </dl>
      </div>
    </li>
  );
}

/** Photographs that support an item, primary first. One request per photograph, on this page only. */
export function EvidenceList({ evidence }: { evidence: Evidence[] }) {
  const sorted = [...evidence].sort((a, b) =>
    a.role === b.role ? a.created_at.localeCompare(b.created_at) : a.role === "primary" ? -1 : 1,
  );
  return (
    <ul className={styles.evidence} aria-label="Evidence photographs">
      {sorted.map((e) => (
        <EvidenceCard key={e.id} evidence={e} />
      ))}
    </ul>
  );
}
