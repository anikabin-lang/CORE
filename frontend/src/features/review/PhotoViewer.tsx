import { useEffect, useMemo, useRef, useState, type PointerEvent } from "react";

import type { Inspection, Media, ModelRun } from "../../api/types";
import { Button } from "../../components/Button";
import { SourceBadge } from "../../components/MockBadge";
import { ErrorState, LoadingState } from "../../components/States";
import { dateTime } from "../common/format";
import { Section } from "../common/ui";
import { tileId } from "../media/MediaGallery";
import { useMediaItem } from "../media/queries";
import { useOrg } from "../organizations/OrgContext";

import { AddDetectionForm } from "./AddDetectionForm";
import { addedOf, asFractions, clampBox, humanLabel, STATE_TEXT, type Box } from "./geometry";
import { Overlay, OverlayLegend, type Marked } from "./Overlay";
import { PredictionCard } from "./PredictionCard";
import {
  isActiveRun,
  useMediaReviews,
  usePhotoPredictions,
  type Prediction,
  type Review,
} from "./queries";
import styles from "./review.module.css";
import { SegmentationSummary } from "./SegmentationSummary";
import { classOf } from "./taxonomy";

const TYPING = new Set(["INPUT", "SELECT", "TEXTAREA"]);

/** Labels seen on this photograph, offered as suggestions (the API has no label list). */
function seenLabels(predictions: Prediction[], added: Review[]): string[] {
  const all = new Set<string>();
  for (const p of predictions) {
    if (p.label) all.add(p.label);
    if (p.current_review?.corrected_label) all.add(p.current_review.corrected_label);
    for (const c of asFractions(p.composition?.["components"])) all.add(c.label);
  }
  for (const r of added) if (r.corrected_label) all.add(r.corrected_label);
  return [...all].sort();
}

function DrawLayer({ onDraft }: { onDraft: (box: Box) => void }) {
  const start = useRef<{ x: number; y: number } | null>(null);
  const at = (e: PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const clamp = (n: number) => Math.min(Math.max(n, 0), 1);
    return {
      x: clamp((e.clientX - r.left) / (r.width || 1)),
      y: clamp((e.clientY - r.top) / (r.height || 1)),
    };
  };
  return (
    <div
      className={styles.drawLayer}
      aria-hidden="true"
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture?.(e.pointerId);
        start.current = at(e);
        onDraft(clampBox({ ...start.current, w: 0, h: 0 }));
      }}
      onPointerMove={(e) => {
        const s = start.current;
        if (!s) return;
        const p = at(e);
        onDraft(
          clampBox({
            x: Math.min(s.x, p.x),
            y: Math.min(s.y, p.y),
            w: Math.abs(p.x - s.x),
            h: Math.abs(p.y - s.y),
          }),
        );
      }}
      onPointerUp={() => (start.current = null)}
      onPointerCancel={() => (start.current = null)}
    />
  );
}

/**
 * One photograph at a readable size with the selected run's predictions and every
 * detection a reviewer added. Arrow keys move between photographs; Escape closes and
 * returns focus to the photograph's thumbnail.
 */
export function PhotoViewer({
  inspection,
  media,
  photos,
  run,
  canReview,
  onNavigate,
  onClose,
}: {
  inspection: Inspection;
  media: Media;
  photos: Media[];
  run: ModelRun | null;
  canReview: boolean;
  onNavigate: (mediaId: string) => void;
  onClose: () => void;
}) {
  const { orgId } = useOrg();
  const fresh = useMediaItem(orgId, media.id); // re-signed preview URL
  const m = fresh.data ?? media;
  const predictions = usePhotoPredictions(orgId, run, media.id);
  const reviews = useMediaReviews(orgId, media.id);
  const [showOverlay, setShowOverlay] = useState(true);
  const [maskOpacity, setMaskOpacity] = useState(0.5);
  const [draft, setDraft] = useState<Box | null>(null);
  const [drawing, setDrawing] = useState(false);
  const region = useRef<HTMLDivElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  const index = photos.findIndex((p) => p.id === media.id);
  const prev = index > 0 ? photos[index - 1] : undefined;
  const next = index >= 0 && index < photos.length - 1 ? photos[index + 1] : undefined;
  const name = m.original_filename ?? "Photograph";

  // Mounted once per photograph (keyed by id): move focus to its name.
  useEffect(() => {
    if (!region.current?.contains(document.activeElement)) heading.current?.focus();
  }, []);

  const close = () => {
    document.getElementById(tileId(media.id))?.focus();
    onClose();
  };

  const all = useMemo(() => predictions.data ?? [], [predictions.data]);
  const added = useMemo(() => addedOf(reviews.data ?? []), [reviews.data]);
  const shapes: Marked<Prediction>[] = all
    .filter((p) => p.type !== "composition")
    .map((item, i) => ({ mark: String(i + 1), item }));
  const compositions: Marked<Prediction>[] = all
    .filter((p) => p.type === "composition")
    .map((item, i) => ({ mark: `C${i + 1}`, item }));
  const addedMarks: Marked<Review>[] = added.map((item, i) => ({ mark: `A${i + 1}`, item }));
  const labels = useMemo(() => seenLabels(all, added), [all, added]);
  const width = m.preview_width ?? m.width ?? 4;
  const height = m.preview_height ?? m.height ?? 3;
  const taxonomy = run ? `${run.model.taxonomy_id} ${run.model.taxonomy_version}` : null;

  return (
    <div
      ref={region}
      className={styles.viewer}
      onKeyDown={(e) => {
        if (TYPING.has((e.target as HTMLElement).tagName)) return;
        if (e.key === "ArrowLeft" && prev) {
          e.preventDefault();
          onNavigate(prev.id);
        } else if (e.key === "ArrowRight" && next) {
          e.preventDefault();
          onNavigate(next.id);
        } else if (e.key === "Escape") {
          e.preventDefault();
          close();
        }
      }}
    >
      <Section
        title="Photograph viewer"
        actions={
          <>
            <Button
              variant="secondary"
              disabled={!prev}
              onClick={() => prev && onNavigate(prev.id)}
            >
              Previous photograph
            </Button>
            <Button
              variant="secondary"
              disabled={!next}
              onClick={() => next && onNavigate(next.id)}
            >
              Next photograph
            </Button>
            <Button variant="secondary" onClick={close}>
              Close viewer
            </Button>
          </>
        }
      >
        <div>
          <div className={styles.viewerHead}>
            <h3 ref={heading} tabIndex={-1}>
              {name}
            </h3>
            <span className={styles.mono}>
              {index >= 0 ? `${index + 1} of ${photos.length}` : ""} · ← → to move, Esc to close
            </span>
          </div>
          <div className={styles.viewerBody}>
            <div className={styles.stageCol}>
              <div
                className={`${styles.stage} ${drawing ? styles.stageDrawing : ""}`}
                style={{
                  aspectRatio: `${width} / ${height}`,
                  maxWidth: `calc(75vh * ${width / height})`,
                }}
              >
                {m.preview_url ? (
                  <img src={m.preview_url} alt={`Photograph ${name}`} className={styles.image} />
                ) : (
                  <p className={styles.noImage}>The preview is not available.</p>
                )}
                {showOverlay ? (
                  <Overlay
                    predictions={shapes}
                    added={addedMarks}
                    draft={draft}
                    maskOpacity={maskOpacity}
                  />
                ) : null}
                {drawing ? <DrawLayer onDraft={setDraft} /> : null}
              </div>
              <label className={styles.toggle}>
                <input
                  type="checkbox"
                  checked={showOverlay}
                  onChange={(e) => setShowOverlay(e.target.checked)}
                />
                Show overlays on the photograph
              </label>
              {addedMarks.length === 0 &&
              shapes.some(({ item }) => classOf(item, item.label)) ? null : (
                <OverlayLegend />
              )}
            </div>
            <div className={styles.panel}>
              <RunNote run={run} />
              <SegmentationSummary
                predictions={all}
                opacity={maskOpacity}
                onOpacity={setMaskOpacity}
              />
              {run && predictions.isPending ? <LoadingState label="Loading predictions…" /> : null}
              {predictions.isError ? (
                <ErrorState error={predictions.error} onRetry={() => void predictions.refetch()} />
              ) : null}
              {run && predictions.isSuccess && all.length === 0 ? (
                <p className={styles.hint}>
                  {isActiveRun(run)
                    ? "The run is still working; predictions appear when this photograph is done."
                    : "The selected run made no predictions for this photograph."}
                </p>
              ) : null}
              {all.length > 0 ? (
                <div className={styles.cards} aria-label="Predictions" role="list">
                  {[...shapes, ...compositions].map(({ mark, item }) => (
                    <div role="listitem" key={item.id}>
                      <PredictionCard
                        mark={mark}
                        prediction={item}
                        canReview={canReview}
                        labels={labels}
                      />
                    </div>
                  ))}
                </div>
              ) : null}
              <AddedList items={addedMarks} error={reviews.error} />
              {canReview ? (
                <AddDetectionForm
                  key={media.id}
                  mediaId={media.id}
                  defaultType={inspection.context === "pre_demolition" ? "instance" : "region"}
                  labels={labels}
                  taxonomy={taxonomy}
                  draft={draft}
                  onDraft={setDraft}
                  drawing={drawing}
                  onDrawing={setDrawing}
                />
              ) : null}
            </div>
          </div>
        </div>
      </Section>
    </div>
  );
}

function RunNote({ run }: { run: ModelRun | null }) {
  if (!run) {
    return (
      <p className={styles.hint}>
        No model run is selected. Choose &ldquo;Show results&rdquo; on a run below to see its
        predictions here.
      </p>
    );
  }
  return (
    <p className={styles.runNote}>
      <SourceBadge source={run.source} />
      <span>
        Predictions of the run queued {dateTime(run.queued_at)}. Each run&apos;s results are kept
        separately; there is no combined latest result per photograph yet.
      </span>
    </p>
  );
}

function AddedList({ items, error }: { items: Marked<Review>[]; error: unknown }) {
  if (error) return <ErrorState error={error} />;
  if (items.length === 0) return null;
  return (
    <div>
      <h4 className={styles.subhead}>Added by reviewers</h4>
      <ul className={styles.addedList} aria-label="Detections added by reviewers">
        {items.map(({ mark, item: r }) => (
          <li key={r.id} className={`${styles.card} ${styles.card_added}`}>
            <span className={`${styles.cardMark} ${styles.marker_added}`} aria-hidden="true">
              {mark}
            </span>
            <strong>{humanLabel(r.corrected_label)}</strong>
            <span>
              {STATE_TEXT.added} ({r.type === "region" ? "material region" : "object"}),{" "}
              {dateTime(r.created_at)}.
            </span>
            {r.comment ? <q>{r.comment}</q> : null}
          </li>
        ))}
      </ul>
    </div>
  );
}
