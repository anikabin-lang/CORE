import type { ModelRun } from "../../api/types";
import { useI18n } from "../../i18n/I18nProvider";

import { AddDetectionForm } from "./AddDetectionForm";
import { currentLabel, humanLabel, stateText, type Box } from "./geometry";
import type { DecodedMask } from "./maskCache";
import type { Marked } from "./Overlay";
import { PredictionCard } from "./PredictionCard";
import type { Prediction, Review } from "./queries";
import styles from "./review.module.css";
import { SegmentationSummary } from "./SegmentationSummary";
import { classOf, taxonomyClasses } from "./taxonomy";
import { defaultAddType } from "./viewerLogic";

type SelectId = (next: string | null | ((cur: string | null) => string | null)) => void;

function AddedList({ reviews }: { reviews: Review[] }) {
  const { t } = useI18n();
  const added = reviews.filter((r) => r.decision === "added");
  if (added.length === 0) return null;
  return (
    <ul className={styles.addedList} aria-label={t("review.addedByReviewerHeading")}>
      {added.map((r, i) => {
        const cls = classOf(r.corrected_label, t);
        return (
          <li key={r.id} className={`${styles.card} ${styles.card_added}`}>
            <span className={`${styles.cardMark} ${styles.marker_added}`} aria-hidden="true">
              +{i + 1}
            </span>
            <strong>{cls?.name ?? humanLabel(r.corrected_label)}</strong>
            <span className={styles.small}>{stateText("added", t)}.</span>
            {r.comment ? <span>“{r.comment}”</span> : null}
          </li>
        );
      })}
    </ul>
  );
}

function PredictionList({
  marked,
  shares,
  decodedMasks,
  canReview,
  video,
  selectedId,
  onSelect,
}: {
  marked: Marked[];
  shares: Map<string, number>;
  decodedMasks: Map<string, DecodedMask>;
  canReview: boolean;
  video: boolean;
  selectedId: string | null;
  onSelect: SelectId;
}) {
  const { t } = useI18n();
  if (marked.length === 0) {
    return (
      <p className={styles.hint}>
        {video ? t("review.noDetectionsFrame") : t("review.noDetectionsPhoto")}
      </p>
    );
  }
  return (
    <ul className={styles.cards} aria-label={t("review.detectedDetailsAria")}>
      {marked.map(({ mark, item }) => {
        const label = currentLabel(item);
        return (
          <li key={item.id}>
            <PredictionCard
              prediction={item}
              mark={mark}
              canReview={canReview}
              decodedMask={decodedMasks.get(item.id)}
              materialShare={label ? (shares.get(label) ?? null) : null}
              selected={selectedId === item.id}
              onSelect={() => onSelect((cur) => (cur === item.id ? null : item.id))}
            />
          </li>
        );
      })}
    </ul>
  );
}

export type QueryState = "pending" | "error" | "ready";

/** The right-hand panel: the run's state, the material summary and one card per prediction. */
function RunResults({
  run,
  state,
  predictions,
  marked,
  shares,
  decodedMasks,
  canReview,
  video,
  opacity,
  onOpacity,
  selectedId,
  onSelect,
}: {
  run: ModelRun | null;
  state: QueryState;
  predictions: Prediction[];
  marked: Marked[];
  shares: Map<string, number>;
  decodedMasks: Map<string, DecodedMask>;
  canReview: boolean;
  video: boolean;
  opacity: number;
  onOpacity: (next: number) => void;
  selectedId: string | null;
  onSelect: SelectId;
}) {
  const { t } = useI18n();
  if (!run) return <p className={styles.hint}>{t("review.noRunYetHint")}</p>;
  if (state === "pending") return <p className={styles.hint}>{t("review.loadingPredictions")}</p>;
  if (state === "error") {
    return (
      <p role="alert" className={styles.error}>
        {t("review.errorPredictions")}
      </p>
    );
  }
  return (
    <>
      {run.status === "queued" || run.status === "running" ? (
        <p className={styles.hint}>{t("review.runningRefreshHint")}</p>
      ) : null}
      <SegmentationSummary
        predictions={predictions}
        opacity={opacity}
        onOpacity={onOpacity}
        showOpacityControl={false}
        decodedMasks={decodedMasks}
        selectedPredictionId={selectedId}
        onSelectPrediction={onSelect}
      />
      <PredictionList
        marked={marked}
        shares={shares}
        decodedMasks={decodedMasks}
        canReview={canReview}
        video={video}
        selectedId={selectedId}
        onSelect={onSelect}
      />
    </>
  );
}

/** Everything beside the photograph: results, reviewer additions and the add-a-detection form. */
export function ViewerResults({
  run,
  state,
  predictions,
  marked,
  shares,
  decodedMasks,
  canReview,
  video,
  opacity,
  onOpacity,
  selectedId,
  onSelect,
  reviews,
  mediaId,
  draft,
  onDraft,
  drawing,
  onDrawing,
}: {
  run: ModelRun | null;
  state: QueryState;
  predictions: Prediction[];
  marked: Marked[];
  shares: Map<string, number>;
  decodedMasks: Map<string, DecodedMask>;
  canReview: boolean;
  video: boolean;
  opacity: number;
  onOpacity: (next: number) => void;
  selectedId: string | null;
  onSelect: SelectId;
  reviews: Review[];
  mediaId: string;
  draft: Box | null;
  onDraft: (box: Box | null) => void;
  drawing: boolean;
  onDrawing: (next: boolean | ((cur: boolean) => boolean)) => void;
}) {
  const { t } = useI18n();
  return (
    <div className={styles.panel}>
      <RunResults
        run={run}
        state={state}
        predictions={predictions}
        marked={marked}
        shares={shares}
        decodedMasks={decodedMasks}
        canReview={canReview}
        video={video}
        opacity={opacity}
        onOpacity={onOpacity}
        selectedId={selectedId}
        onSelect={onSelect}
      />
      <AddedList reviews={reviews} />
      {canReview ? (
        <details className={styles.history}>
          <summary>{t("review.addedMissedSummary")}</summary>
          <AddDetectionForm
            mediaId={mediaId}
            defaultType={defaultAddType(run)}
            labels={taxonomyClasses(t).map((c) => c.code)}
            taxonomy={run ? `${run.model.taxonomy_id} ${run.model.taxonomy_version}` : null}
            draft={draft}
            onDraft={onDraft}
            drawing={drawing}
            onDrawing={onDrawing}
          />
        </details>
      ) : null}
    </div>
  );
}
