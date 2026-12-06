import { useEffect, useMemo, useRef, useState } from "react";

import type { Media, ModelRun } from "../../api/types";
import { useI18n } from "../../i18n/I18nProvider";
import { formatTimestampMs } from "../common/format";
import { Section } from "../common/ui";

import { clampBox, type Box } from "./geometry";
import { hitTestPredictions, useMaskTelemetry } from "./maskCache";
import { MaterialLegend, OverlayLegend, type Marked } from "./Overlay";
import { useMediaReviews, usePhotoPredictions } from "./queries";
import styles from "./review.module.css";
import {
  Filmstrip,
  SelectionStatus,
  VideoPanel,
  ViewerHeader,
  ViewerStage,
  ViewerToolbar,
  type ViewMode,
  type Zoom,
} from "./ViewerParts";
import {
  clickOnImage,
  describePredictions,
  materialSharesOf,
  nextHit,
  orderPredictions,
  pickTitle,
  useScopedState,
  useViewerKeys,
} from "./viewerLogic";
import { ViewerResults, type QueryState } from "./ViewerResults";

function queryState(q: { isPending: boolean; isError: boolean }): QueryState {
  if (q.isPending) return "pending";
  return q.isError ? "error" : "ready";
}

export interface PhotoViewerProps {
  orgId: string;
  photos: Media[];
  index: number;
  activeVideo?: Media | null;
  run: ModelRun | null;
  allRuns?: ModelRun[];
  failedInputIds?: Set<string>;
  canReview: boolean;
  onSelectPhoto: (mediaId: string) => void;
  onSelectRun?: (runId: string) => void;
  onClose: () => void;
}

/**
 * Primary AI Inspection Results Workbench: large segmented photograph with
 * Original / AI Highlights mode, opacity slider, clickable masks, interactive
 * material legend, multi-photo filmstrip, material summary, and human review.
 */
export function PhotoViewer(props: PhotoViewerProps) {
  const m = props.photos[props.index];
  return m ? <LoadedViewer {...props} m={m} /> : null;
}

function FailedNotice({ failed, video }: { failed: boolean; video: boolean }) {
  const { t } = useI18n();
  if (!failed) return null;
  return (
    <div className={styles.partialAlert} role="status">
      {video ? t("review.analysisFailedFrame") : t("review.analysisFailedPhoto")}
    </div>
  );
}

function LoadedViewer({
  m,
  orgId,
  photos,
  index,
  activeVideo = null,
  run,
  allRuns = [],
  failedInputIds,
  canReview,
  onSelectPhoto,
  onSelectRun,
  onClose,
}: PhotoViewerProps & { m: Media }) {
  const { t } = useI18n();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const stageImgRef = useRef<HTMLImageElement>(null);
  const [viewMode, setViewMode] = useState<ViewMode>("highlights");
  const [maskOpacity, setMaskOpacity] = useState(0.45);
  const [zoom, setZoom] = useState<Zoom>(1);
  const [draft, setDraft] = useState<Box | null>(null);
  const [selectedId, setSelectedId] = useScopedState<string | null>(m.id, null);
  const [clickNotice, setClickNotice] = useScopedState<string | null>(m.id, null);
  const [drawing, setDrawing] = useScopedState<boolean>(m.id, false);

  const predictionsQuery = usePhotoPredictions(orgId, run, m.id);
  const reviewsQuery = useMediaReviews(orgId, m.id);
  const predictions = useMemo(() => predictionsQuery.data ?? [], [predictionsQuery.data]);
  const reviews = useMemo(() => reviewsQuery.data ?? [], [reviewsQuery.data]);
  const added = useMemo(() => reviews.filter((r) => r.decision === "added"), [reviews]);
  const decodedMasks = useMaskTelemetry(orgId, predictions, viewMode === "highlights");

  useEffect(() => {
    headingRef.current?.focus();
  }, [m.id]);

  const handleClose = () => {
    const returnId = activeVideo?.id ?? m.id;
    onClose();
    if (returnId) {
      window.requestAnimationFrame(() => {
        document.getElementById(`photo-tile-${returnId}`)?.focus();
      });
    }
  };
  useViewerKeys(
    index,
    photos.map((p) => p.id),
    onSelectPhoto,
    handleClose,
  );

  const video = Boolean(activeVideo);
  const showOverlay = viewMode === "highlights";
  const ordered = orderPredictions(predictions, decodedMasks);
  const marked: Marked[] = ordered.map((item, i) => ({ mark: String(i + 1), item }));
  const { interactive, showKey } = describePredictions(predictions, added.length, showOverlay);
  const selected = predictions.find((p) => p.id === selectedId) ?? null;
  const frameTs = video ? formatTimestampMs(m.frame_timestamp_ms) : null;
  const title = pickTitle(
    activeVideo?.original_filename,
    m.original_filename,
    video ? t("review.inspectionVideoFallback") : t("review.inspectionPhotoFallback"),
  );
  const completedRuns = allRuns.filter(
    (r) => r.status === "succeeded" || r.status === "partially_succeeded",
  );

  const handleStageClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const img = stageImgRef.current;
    if (drawing || !showOverlay || !img || predictions.length === 0) return;
    const point = clickOnImage(img, e.clientX, e.clientY);
    if (!point) return;
    const hits = hitTestPredictions(point[0], point[1], predictions, decodedMasks);
    if (hits.length === 0) {
      setSelectedId(null);
      setClickNotice(t("review.noMaterialAtPoint"));
      return;
    }
    setSelectedId(nextHit(hits, selectedId).id);
    setClickNotice(null);
  };

  return (
    <Section
      title={t("review.workbenchTitle")}
      note={run ? `${run.model.name} ${run.model.version}` : t("review.workbenchEmptyNote")}
    >
      <div
        className={styles.viewer}
        role="region"
        aria-label={video ? t("review.videoViewerAria") : t("review.photoViewerAria")}
      >
        <ViewerHeader
          headingRef={headingRef}
          title={title}
          video={video}
          index={index}
          total={photos.length}
          frameTs={frameTs}
          run={run}
          runs={completedRuns}
          onSelectRun={onSelectRun}
          onClose={handleClose}
        />

        <FailedNotice failed={Boolean(failedInputIds?.has(m.id))} video={video} />

        <div className={styles.viewerBody}>
          <div className={styles.stageCol}>
            <ViewerToolbar
              viewMode={viewMode}
              onViewMode={setViewMode}
              opacity={maskOpacity}
              onOpacity={setMaskOpacity}
              zoom={zoom}
              onZoom={setZoom}
            />
            <ViewerStage
              src={m.preview_url ?? m.thumbnail_url ?? null}
              title={title}
              zoom={zoom}
              drawing={drawing}
              interactive={interactive}
              imgRef={stageImgRef}
              onClick={handleStageClick}
              overlay={{
                predictions: marked,
                added,
                maskOpacity,
                selectedPredictionId: selectedId,
                decodedMasks,
                showHighlights: showOverlay,
              }}
              draft={draft}
              onDraft={(next) => setDraft(clampBox(next))}
              onDrawEnd={() => setDrawing(false)}
            />
            <SelectionStatus
              prediction={selected}
              decodedMask={selected ? decodedMasks.get(selected.id) : undefined}
              notice={clickNotice}
              onClear={() => setSelectedId(null)}
            />
            <MaterialLegend
              predictions={predictions}
              decodedMasks={decodedMasks}
              selectedPredictionId={selectedId}
              onSelect={setSelectedId}
            />
            {showKey ? <OverlayLegend /> : null}
            {photos.length > 1 || video ? (
              <Filmstrip
                orgId={orgId}
                photos={photos}
                index={index}
                video={video}
                frameTs={frameTs}
                failedInputIds={failedInputIds}
                run={run}
                currentPredictions={predictions}
                onSelectPhoto={onSelectPhoto}
              />
            ) : null}
            {activeVideo ? (
              <VideoPanel
                video={activeVideo}
                frameMs={m.frame_timestamp_ms ?? null}
                frameKey={m.id}
                frameCount={photos.length}
              />
            ) : null}
          </div>

          <ViewerResults
            run={run}
            state={queryState(predictionsQuery)}
            predictions={predictions}
            marked={marked}
            shares={materialSharesOf(predictions)}
            decodedMasks={decodedMasks}
            canReview={canReview}
            video={video}
            opacity={maskOpacity}
            onOpacity={(next) => {
              setMaskOpacity(next);
              setViewMode("highlights");
            }}
            selectedId={selectedId}
            onSelect={setSelectedId}
            reviews={reviews}
            mediaId={m.id}
            draft={draft}
            onDraft={setDraft}
            drawing={drawing}
            onDrawing={setDrawing}
          />
        </div>
      </div>
    </Section>
  );
}
