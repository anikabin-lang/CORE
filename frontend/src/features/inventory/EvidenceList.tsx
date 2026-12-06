import { Link } from "react-router";

import { Badge, StatusBadge } from "../../components/Badge";
import { SourceBadge } from "../../components/MockBadge";
import { useI18n } from "../../i18n/I18nProvider";
import { useMediaItem } from "../media/queries";
import { useOrg } from "../organizations/OrgContext";

import styles from "./inventory.module.css";
import { detectionLabel, usePrediction, type Evidence } from "./queries";
import { categoryLabel, person } from "./vocabulary";

/** Where a piece of evidence came from: a reviewed prediction, an added review, or a photograph. */
function Provenance({ evidence }: { evidence: Evidence }) {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const prediction = usePrediction(orgId, evidence.prediction_id);
  if (evidence.prediction_id) {
    const p = prediction.data;
    return (
      <>
        <dt>{t("inventory.sourceLabel")}</dt>
        <dd>
          <span className={styles.choiceBadges}>
            {t("inventory.basisReviewed")}
            {p ? <SourceBadge source={p.source} /> : null}
          </span>
        </dd>
        {p ? (
          <>
            <dt>{t("inventory.detectedLabel")}</dt>
            <dd>{categoryLabel(detectionLabel(p), t)}</dd>
            <dt>{t("inventory.reviewLabel")}</dt>
            <dd>
              <StatusBadge status={p.review_status} />
            </dd>
            <dt>{t("inventory.modelLabel")}</dt>
            <dd>
              {p.model.name} {p.model.version}
            </dd>
          </>
        ) : prediction.isError ? (
          <>
            <dt>{t("inventory.detectionLabel")}</dt>
            <dd>{t("inventory.couldNotLoadPrediction")}</dd>
          </>
        ) : null}
      </>
    );
  }
  if (evidence.human_review_id) {
    return (
      <>
        <dt>{t("inventory.sourceLabel")}</dt>
        <dd>{t("inventory.addedByReviewer")}</dd>
      </>
    );
  }
  return (
    <>
      <dt>{t("inventory.sourceLabel")}</dt>
      <dd>{t("inventory.photographNoDetection")}</dd>
    </>
  );
}

function EvidenceCard({ evidence }: { evidence: Evidence }) {
  const { orgId, me } = useOrg();
  const { t, formatDateTime } = useI18n();
  const media = useMediaItem(orgId, evidence.media_asset_id);
  const m = media.data;
  const name =
    m?.original_filename ??
    t("inventory.photoFallbackName", { id: evidence.media_asset_id.slice(0, 8) });
  const src = m?.preview_url ?? m?.thumbnail_url ?? null;
  return (
    <li>
      {src ? (
        <img
          className={styles.photo}
          src={src}
          alt={t("inventory.evidenceAlt", { name })}
          loading="lazy"
        />
      ) : (
        <div className={styles.noPhoto}>
          {media.isPending ? t("inventory.loadingPhoto") : t("inventory.noPreview")}
        </div>
      )}
      <div className={styles.evidenceBody}>
        <span className={styles.choiceBadges}>
          {evidence.role === "primary" ? (
            <Badge tone="info">{t("inventory.primaryBadge")}</Badge>
          ) : (
            <Badge>{t("inventory.supportingBadge")}</Badge>
          )}
        </span>
        <dl>
          <dt>{t("inventory.photographLabel")}</dt>
          <dd>{name}</dd>
          <Provenance evidence={evidence} />
          {m?.inspection_id ? (
            <>
              <dt>{t("inventory.inspectionLabel")}</dt>
              <dd>
                <Link to={`/orgs/${orgId}/inspections/${m.inspection_id}`}>
                  {t("inventory.openInspection")}
                </Link>
              </dd>
            </>
          ) : null}
          <dt>{t("inventory.linkedLabel")}</dt>
          <dd>
            {formatDateTime(evidence.created_at)} · {person(evidence.created_by, me.user.id, t)}
          </dd>
        </dl>
      </div>
    </li>
  );
}

/** Photographs that support an item, primary first. One request per photograph, on this page only. */
export function EvidenceList({ evidence }: { evidence: Evidence[] }) {
  const { t } = useI18n();
  const sorted = [...evidence].sort((a, b) =>
    a.role === b.role ? a.created_at.localeCompare(b.created_at) : a.role === "primary" ? -1 : 1,
  );
  return (
    <ul className={styles.evidence} aria-label={t("inventory.evidencePhotosAria")}>
      {sorted.map((e) => (
        <EvidenceCard key={e.id} evidence={e} />
      ))}
    </ul>
  );
}
