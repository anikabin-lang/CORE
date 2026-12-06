import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useMemo, useRef, useState } from "react";

import type { Media, ModelRun } from "../../api/types";
import { Badge, StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SourceBadge } from "../../components/MockBadge";
import { useI18n } from "../../i18n/I18nProvider";
import { formatTimestampMs } from "../common/format";
import { Section } from "../common/ui";
import { orgKey } from "../organizations/queries";

import { AddDetectionForm } from "./AddDetectionForm";
import { clampBox, currentLabel, humanLabel, asFractions, stateText, type Box } from "./geometry";
import { hitTestPredictions, useMaskTelemetry, type DecodedMask } from "./maskCache";
import { MaterialLegend, Overlay, OverlayLegend, type Marked } from "./Overlay";
import { PredictionCard } from "./PredictionCard";
import { useMediaReviews, usePhotoPredictions, type Prediction } from "./queries";
import styles from "./review.module.css";
import { SegmentationSummary } from "./SegmentationSummary";
import { classOf, taxonomyClasses } from "./taxonomy";

type Drag = { origin: [number, number]; box: Box };
type ViewMode = "highlights" | "original";

function pointInElement(el: HTMLElement, clientX: number, clientY: number): [number, number] {
  const rect = el.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return [0, 0];
  return [
    Math.min(1, Math.max(0, (clientX - rect.left) / rect.width)),
    Math.min(1, Math.max(0, (clientY - rect.top) / rect.height)),
  ];
}

function inField(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target instanceof HTMLInputElement && target.type === "range") return true;
  return Boolean(target.closest("input, textarea, select, [contenteditable]"));
}

function DrawLayer({
  box,
  onChange,
  onEnd,
}: {
  box: Box | null;
  onChange: (box: Box) => void;
  onEnd: () => void;
}) {
  const { t } = useI18n();
  const layer = useRef<HTMLDivElement>(null);
  const [drag, setDrag] = useState<Drag | null>(null);

  const down = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0 || !layer.current) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const pt = pointInElement(layer.current, e.clientX, e.clientY);
    const next = { x: pt[0], y: pt[1], w: 0, h: 0 };
    setDrag({ origin: pt, box: next });
    onChange(next);
  };

  const move = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!drag || !layer.current) return;
    const [x2, y2] = pointInElement(layer.current, e.clientX, e.clientY);
    const [x1, y1] = drag.origin;
    const next = {
      x: Math.min(x1, x2),
      y: Math.min(y1, y2),
      w: Math.abs(x2 - x1),
      h: Math.abs(y2 - y1),
    };
    setDrag({ ...drag, box: next });
    onChange(next);
  };

  const up = () => {
    if (!drag) return;
    setDrag(null);
    if (box && box.w >= 0.01 && box.h >= 0.01) onEnd();
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const base = box ?? { x: 0.25, y: 0.25, w: 0.3, h: 0.3 };
    const step = 0.02;
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      if (base.w >= 0.01 && base.h >= 0.01) onEnd();
      return;
    }
    let next: Box | null = null;
    if (e.shiftKey) {
      if (e.key === "ArrowRight") next = { ...base, w: Math.min(1 - base.x, base.w + step) };
      else if (e.key === "ArrowLeft") next = { ...base, w: Math.max(0.02, base.w - step) };
      else if (e.key === "ArrowDown") next = { ...base, h: Math.min(1 - base.y, base.h + step) };
      else if (e.key === "ArrowUp") next = { ...base, h: Math.max(0.02, base.h - step) };
    } else {
      if (e.key === "ArrowRight") next = { ...base, x: Math.min(1 - base.w, base.x + step) };
      else if (e.key === "ArrowLeft") next = { ...base, x: Math.max(0, base.x - step) };
      else if (e.key === "ArrowDown") next = { ...base, y: Math.min(1 - base.h, base.y + step) };
      else if (e.key === "ArrowUp") next = { ...base, y: Math.max(0, base.y - step) };
    }
    if (next) {
      e.preventDefault();
      onChange(clampBox(next));
    }
  };

  return (
    <div
      ref={layer}
      tabIndex={0}
      role="application"
      className={styles.drawLayer}
      aria-label={t("review.dragToOutlineAria")}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={up}
      onKeyDown={onKeyDown}
    />
  );
}

function AddedList({ reviews }: { reviews: ReturnType<typeof useMediaReviews>["data"] }) {
  const { t } = useI18n();
  const added = (reviews ?? []).filter((r) => r.decision === "added");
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

function exactPct(p: Prediction, decoded: DecodedMask | undefined): number | null {
  if (decoded && decoded.totalImagePixels > 0) {
    return (decoded.visiblePixelCount / decoded.totalImagePixels) * 100;
  }
  if (p.mask && p.mask.width > 0 && p.mask.height > 0 && p.mask.pixel_count != null) {
    return (p.mask.pixel_count / (p.mask.width * p.mask.height)) * 100;
  }
  if (p.area_fraction !== null && p.area_fraction !== undefined) {
    return p.area_fraction * 100;
  }
  return null;
}

/**
 * Primary AI Inspection Results Workbench: large segmented photograph with
 * Original / AI Highlights mode, opacity slider, clickable masks, interactive
 * material legend, multi-photo filmstrip, material summary, and human review.
 */
export function PhotoViewer({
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
}: {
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
}) {
  const { t, formatDateTime, formatNumber, localizeStatus } = useI18n();
  const m = photos[index];
  const headingRef = useRef<HTMLHeadingElement>(null);
  const stageImgRef = useRef<HTMLImageElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const opacityId = useId();
  const [viewMode, setViewMode] = useState<ViewMode>("highlights");
  const [maskOpacity, setMaskOpacity] = useState(0.45);
  const [zoom, setZoom] = useState<1 | 1.5 | 2>(1);
  const [selectionState, setSelectionState] = useState<{
    mediaId: string;
    predictionId: string | null;
  } | null>(null);
  const [noticeState, setNoticeState] = useState<{ mediaId: string; text: string | null } | null>(
    null,
  );
  const [drawingState, setDrawingState] = useState<{ mediaId: string; active: boolean }>({
    mediaId: "",
    active: false,
  });
  const [draft, setDraft] = useState<Box | null>(null);

  const selectedPredictionId =
    m && selectionState?.mediaId === m.id ? selectionState.predictionId : null;
  const clickNotice = m && noticeState?.mediaId === m.id ? noticeState.text : null;
  const drawing = m ? drawingState.mediaId === m.id && drawingState.active : false;

  const setSelectedPredictionId = (
    next: string | null | ((cur: string | null) => string | null),
  ) => {
    if (!m) return;
    setSelectionState((cur) => {
      const currentVal = cur?.mediaId === m.id ? cur.predictionId : null;
      const resolved = typeof next === "function" ? next(currentVal) : next;
      return { mediaId: m.id, predictionId: resolved };
    });
  };
  const setClickNotice = (text: string | null) => {
    if (!m) return;
    setNoticeState({ mediaId: m.id, text });
  };
  const setDrawing = (next: boolean | ((cur: boolean) => boolean)) => {
    if (!m) return;
    setDrawingState((cur) => {
      const currentVal = cur.mediaId === m.id && cur.active;
      const resolved = typeof next === "function" ? next(currentVal) : next;
      return { mediaId: m.id, active: resolved };
    });
  };

  const queryClient = useQueryClient();
  const predictionsQuery = usePhotoPredictions(orgId, run, m?.id ?? "");
  const reviewsQuery = useMediaReviews(orgId, m?.id ?? "");
  const predictions = useMemo(() => predictionsQuery.data ?? [], [predictionsQuery.data]);
  const reviews = useMemo(() => reviewsQuery.data ?? [], [reviewsQuery.data]);
  const added = useMemo(() => reviews.filter((r) => r.decision === "added"), [reviews]);

  const decodedMasks = useMaskTelemetry(orgId, predictions, viewMode === "highlights");

  useEffect(() => {
    headingRef.current?.focus();
  }, [m?.id]);

  const handleClose = () => {
    const returnId = activeVideo?.id ?? m?.id;
    onClose();
    if (returnId) {
      window.requestAnimationFrame(() => {
        document.getElementById(`photo-tile-${returnId}`)?.focus();
      });
    }
  };

  useEffect(() => {
    const player = videoRef.current;
    if (!player || m?.frame_timestamp_ms === null || m?.frame_timestamp_ms === undefined) return;
    if (player.readyState >= 1) {
      player.currentTime = m.frame_timestamp_ms / 1000;
    }
  }, [m?.id, m?.frame_timestamp_ms]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        handleClose();
        return;
      }
      if (inField(e.target)) return;
      if (e.key === "ArrowLeft" && index > 0) {
        onSelectPhoto(photos[index - 1]!.id);
      } else if (e.key === "ArrowRight" && index < photos.length - 1) {
        onSelectPhoto(photos[index + 1]!.id);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [index, photos, onSelectPhoto, m?.id]);

  if (!m) return null;

  const isVideoMode = Boolean(activeVideo);
  const src = m.preview_url ?? m.thumbnail_url;
  const frameTs = isVideoMode ? formatTimestampMs(m.frame_timestamp_ms) : null;
  const videoDuration = activeVideo?.duration_ms
    ? formatTimestampMs(activeVideo.duration_ms)
    : null;
  const title =
    activeVideo?.original_filename ??
    m.original_filename ??
    (isVideoMode ? t("review.inspectionVideoFallback") : t("review.inspectionPhotoFallback"));
  const failedInRun = Boolean(failedInputIds?.has(m.id));
  const showOverlay = viewMode === "highlights";

  const materialShares = new Map<string, number>();
  const compositionPred = predictions.find((p) => p.type === "composition");
  for (const item of asFractions(compositionPred?.composition?.["components"])) {
    materialShares.set(item.label, item.fraction);
  }

  // Sort cards cleanly: detected materials (largest first), container, composition, other instances.
  const orderedPredictions = [...predictions].sort((a, b) => {
    const orderType = (p: Prediction) =>
      p.type === "region"
        ? currentLabel(p) === "container"
          ? 1
          : 0
        : p.type === "instance"
          ? 0
          : 2;
    const diff = orderType(a) - orderType(b);
    if (diff !== 0) return diff;
    const pctA = exactPct(a, decodedMasks.get(a.id)) ?? 0;
    const pctB = exactPct(b, decodedMasks.get(b.id)) ?? 0;
    return pctB - pctA;
  });

  const marked: Marked[] = orderedPredictions.map((item, i) => ({
    mark: String(i + 1),
    item,
  }));

  const hasShapes = predictions.some(
    (p) => p.bbox !== null || p.polygons !== null || p.current_review?.corrected_payload != null,
  );
  const hasMasks = predictions.some((p) => p.mask !== null);
  const hasRegions = predictions.some((p) => p.type === "region");

  const selectedPrediction = selectedPredictionId
    ? (predictions.find((p) => p.id === selectedPredictionId) ?? null)
    : null;
  const selectedLabel = selectedPrediction ? currentLabel(selectedPrediction) : null;
  const selectedCls = classOf(selectedLabel, t);
  const selectedPct = selectedPrediction
    ? exactPct(selectedPrediction, decodedMasks.get(selectedPrediction.id))
    : null;

  const handleStageClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (drawing || !showOverlay || !stageImgRef.current || predictions.length === 0) return;
    const rect = stageImgRef.current.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const u = (e.clientX - rect.left) / rect.width;
    const v = (e.clientY - rect.top) / rect.height;
    if (u < 0 || u > 1 || v < 0 || v > 1) return;

    const hits = hitTestPredictions(u, v, predictions, decodedMasks);
    if (hits.length === 0) {
      setSelectedPredictionId(null);
      setClickNotice(t("review.noMaterialAtPoint"));
      return;
    }

    const currentIdx = hits.findIndex((h) => h.id === selectedPredictionId);
    const chosen =
      currentIdx >= 0 && hits.length > 1 ? hits[(currentIdx + 1) % hits.length]! : hits[0]!;
    setSelectedPredictionId(chosen.id);
    setClickNotice(null);
  };

  const completedRuns = allRuns.filter(
    (r) => r.status === "succeeded" || r.status === "partially_succeeded",
  );

  return (
    <Section
      title={t("review.workbenchTitle")}
      note={run ? `${run.model.name} ${run.model.version}` : t("review.workbenchEmptyNote")}
    >
      <div
        className={styles.viewer}
        role="region"
        aria-label={isVideoMode ? t("review.videoViewerAria") : t("review.photoViewerAria")}
      >
        <div className={styles.viewerHead}>
          <div className={styles.viewerTitleGroup}>
            <h3 ref={headingRef} tabIndex={-1}>
              {title}
            </h3>
            <span className={styles.mono}>
              {isVideoMode
                ? `${t("review.frameCounter", { current: formatNumber(index + 1), total: formatNumber(photos.length) })}${frameTs ? ` · ${frameTs}` : ""}`
                : t("review.photoCounter", {
                    current: formatNumber(index + 1),
                    total: formatNumber(photos.length),
                  })}
            </span>
            {run ? (
              <>
                <StatusBadge status={run.status} />
                {run.source === "mock" ? (
                  <SourceBadge source="mock" />
                ) : (
                  <Badge tone="success">{localizeStatus("live")}</Badge>
                )}
                <span className={styles.mono}>
                  {run.model.name} {run.model.version} ·{" "}
                  {formatDateTime(run.finished_at ?? run.queued_at)}
                </span>
              </>
            ) : null}
          </div>

          <div className={styles.buttons}>
            {completedRuns.length > 1 && onSelectRun ? (
              <label className={styles.runSelectLabel}>
                <span className={styles.mono}>{t("review.selectRunLabel")}</span>
                <select
                  className={styles.runSelect}
                  aria-label={t("review.selectRunAria")}
                  value={run?.id ?? ""}
                  onChange={(e) => onSelectRun(e.target.value)}
                >
                  {completedRuns.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.model.name} {r.model.version} (
                      {r.source === "mock"
                        ? t("review.mockSourceShort")
                        : t("review.liveSourceShort")}
                      )
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
            <Button variant="secondary" onClick={handleClose}>
              {t("common.close")}
            </Button>
          </div>
        </div>

        {failedInRun ? (
          <div className={styles.partialAlert} role="status">
            {isVideoMode ? t("review.analysisFailedFrame") : t("review.analysisFailedPhoto")}
          </div>
        ) : null}

        <div className={styles.viewerBody}>
          <div className={styles.stageCol}>
            <div
              className={styles.toolbar}
              role="toolbar"
              aria-label={t("review.controlsToolbarAria")}
            >
              <div className={styles.segmented} role="group" aria-label={t("review.viewModeAria")}>
                <button
                  type="button"
                  aria-pressed={viewMode === "original"}
                  className={`${styles.segButton} ${viewMode === "original" ? styles.segButtonActive : ""}`}
                  onClick={() => setViewMode("original")}
                >
                  {t("review.modeOriginal")}
                </button>
                <button
                  type="button"
                  aria-pressed={viewMode === "highlights"}
                  className={`${styles.segButton} ${viewMode === "highlights" ? styles.segButtonActive : ""}`}
                  onClick={() => setViewMode("highlights")}
                >
                  {t("review.modeHighlights")}
                </button>
              </div>

              <label htmlFor={opacityId} className={styles.toolbarSlider}>
                <span>{t("review.opacityLabel", { pct: Math.round(maskOpacity * 100) })}</span>
                <input
                  id={opacityId}
                  type="range"
                  min={10}
                  max={90}
                  value={Math.round(maskOpacity * 100)}
                  disabled={viewMode === "original"}
                  aria-label={t("review.opacityAria")}
                  onChange={(e) => setMaskOpacity(Number(e.target.value) / 100)}
                />
              </label>

              <div className={styles.segmented} role="group" aria-label={t("review.zoomAria")}>
                {([1, 1.5, 2] as const).map((level) => (
                  <button
                    key={level}
                    type="button"
                    aria-pressed={zoom === level}
                    className={`${styles.segButton} ${zoom === level ? styles.segButtonActive : ""}`}
                    onClick={() => setZoom(level)}
                  >
                    {level === 1 ? t("review.zoomFit") : `${Math.round(level * 100)}%`}
                  </button>
                ))}
              </div>
            </div>

            <div className={styles.stageViewport}>
              <div
                className={`${styles.stage} ${drawing ? styles.stageDrawing : ""} ${
                  showOverlay && (hasMasks || hasShapes) ? styles.stageInteractive : ""
                }`}
                style={{ width: zoom === 1 ? "100%" : `${Math.round(zoom * 100)}%` }}
                onClick={handleStageClick}
              >
                {src ? (
                  <>
                    <img
                      ref={stageImgRef}
                      src={src}
                      alt={t("review.stageImgAlt", { title })}
                      decoding="async"
                      className={styles.image}
                    />
                    <Overlay
                      predictions={marked}
                      added={added}
                      draft={drawing ? draft : null}
                      maskOpacity={maskOpacity}
                      selectedPredictionId={selectedPredictionId}
                      decodedMasks={decodedMasks}
                      showHighlights={showOverlay}
                    />
                    {drawing ? (
                      <DrawLayer
                        box={draft}
                        onChange={(next) => setDraft(clampBox(next))}
                        onEnd={() => setDrawing(false)}
                      />
                    ) : null}
                  </>
                ) : (
                  <p className={styles.noImage}>{t("review.previewUnavailable")}</p>
                )}
              </div>
            </div>

            {selectedPrediction ? (
              <div className={styles.selectionPill} role="status" aria-live="polite">
                <span
                  className={styles.swatch}
                  style={{ backgroundColor: selectedCls?.colour ?? "var(--concrete-500)" }}
                  aria-hidden="true"
                />
                <span>
                  <strong>{selectedCls?.name ?? humanLabel(selectedLabel)}</strong>
                  {selectedPct !== null
                    ? t("review.selectedPhotoPct", { pct: selectedPct.toFixed(1) })
                    : ""}
                </span>
                <button
                  type="button"
                  className={styles.clearLink}
                  onClick={() => setSelectedPredictionId(null)}
                >
                  {t("review.clearSelection")}
                </button>
              </div>
            ) : clickNotice ? (
              <p className={styles.small} role="status">
                {clickNotice}
              </p>
            ) : null}

            <MaterialLegend
              predictions={predictions}
              decodedMasks={decodedMasks}
              selectedPredictionId={selectedPredictionId}
              onSelect={setSelectedPredictionId}
            />

            {showOverlay && (hasShapes || added.length > 0) && !hasRegions ? (
              <OverlayLegend />
            ) : null}

            {photos.length > 1 || isVideoMode ? (
              <div
                className={styles.filmstripWrap}
                aria-label={isVideoMode ? t("review.videoTimelineAria") : t("review.photoNavAria")}
              >
                <div className={styles.filmstripBar}>
                  <Button
                    variant="secondary"
                    disabled={index <= 0}
                    onClick={() => index > 0 && onSelectPhoto(photos[index - 1]!.id)}
                  >
                    {isVideoMode ? t("review.prevFrame") : t("review.prevPhoto")}
                  </Button>
                  <span className={styles.mono}>
                    {isVideoMode
                      ? `${t("review.frameSlashCounter", { current: formatNumber(index + 1), total: formatNumber(photos.length) })}${frameTs ? ` · ${frameTs}` : ""}`
                      : `${formatNumber(index + 1)} / ${formatNumber(photos.length)}`}
                  </span>
                  <Button
                    variant="secondary"
                    disabled={index >= photos.length - 1}
                    onClick={() =>
                      index < photos.length - 1 && onSelectPhoto(photos[index + 1]!.id)
                    }
                  >
                    {isVideoMode ? t("review.nextFrame") : t("review.nextPhoto")}
                  </Button>
                </div>
                <ul
                  className={styles.filmstrip}
                  aria-label={
                    isVideoMode ? t("review.extractedFramesListAria") : t("review.photosListAria")
                  }
                >
                  {photos.map((item, i) => {
                    const active = item.id === m.id;
                    const itemFailed = Boolean(failedInputIds?.has(item.id));
                    const itemTs = isVideoMode ? formatTimestampMs(item.frame_timestamp_ms) : null;
                    const label =
                      itemTs !== null
                        ? t("review.frameLabel", { n: formatNumber(i + 1) })
                        : (item.original_filename ??
                          t("review.photoLabel", { n: formatNumber(i + 1) }));
                    return (
                      <li key={item.id}>
                        <button
                          type="button"
                          aria-pressed={active}
                          className={`${styles.thumbButton} ${active ? styles.thumbButtonActive : ""}`}
                          onClick={() => onSelectPhoto(item.id)}
                        >
                          {(item.thumbnail_url ?? item.preview_url) ? (
                            <img
                              src={(item.thumbnail_url ?? item.preview_url)!}
                              alt=""
                              loading="lazy"
                              decoding="async"
                              className={styles.thumbImg}
                            />
                          ) : (
                            <span className={styles.thumbPlaceholder} aria-hidden="true">
                              #{i + 1}
                            </span>
                          )}
                          <span className={styles.thumbMeta}>
                            {itemTs ? <span className={styles.timeBadge}>{itemTs}</span> : null}
                            <span className={styles.thumbName}>{label}</span>
                            {itemFailed ? (
                              <Badge tone="danger">{localizeStatus("failed")}</Badge>
                            ) : (
                              (() => {
                                const cachedPreds =
                                  item.id === m.id
                                    ? predictions
                                    : run
                                      ? queryClient.getQueryData<Prediction[]>(
                                          orgKey(orgId, "predictions", "by-photo", run.id, item.id),
                                        )
                                      : undefined;
                                const reviewable = (cachedPreds ?? []).filter(
                                  (p) => p.type !== "composition",
                                );
                                const reviewedCount = reviewable.filter(
                                  (p) => p.review_status !== "unreviewed",
                                ).length;
                                return (
                                  <span className={styles.thumbSubstatus}>
                                    {run ? t("review.analysedStatus") : t("review.readyStatus")}
                                    {cachedPreds && reviewable.length > 0
                                      ? t("review.reviewedCountSub", {
                                          reviewed: formatNumber(reviewedCount),
                                          total: formatNumber(reviewable.length),
                                        })
                                      : ""}
                                  </span>
                                );
                              })()
                            )}
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ) : null}

            {activeVideo ? (
              <section className={styles.videoPanel} aria-label={t("review.sourceVideoAria")}>
                <div className={styles.videoHead}>
                  <strong>{t("review.sourceVideoTitle")}</strong>
                  <span className={styles.mono}>
                    {videoDuration
                      ? t("review.sourceVideoDuration", { duration: videoDuration })
                      : ""}
                    {photos.length === 1
                      ? t("review.sourceVideoMetaSingle")
                      : t("review.sourceVideoMeta", { count: formatNumber(photos.length) })}
                  </span>
                </div>
                {(activeVideo.preview_url ?? activeVideo.download_url) ? (
                  <video
                    ref={videoRef}
                    className={styles.videoPlayer}
                    controls
                    preload="metadata"
                    poster={activeVideo.thumbnail_url ?? undefined}
                    src={(activeVideo.preview_url ?? activeVideo.download_url)!}
                  />
                ) : (
                  <p className={styles.hint}>{t("review.sourceVideoUnavailable")}</p>
                )}
              </section>
            ) : null}
          </div>

          <div className={styles.panel}>
            {!run ? (
              <p className={styles.hint}>{t("review.noRunYetHint")}</p>
            ) : predictionsQuery.isPending ? (
              <p className={styles.hint}>{t("review.loadingPredictions")}</p>
            ) : predictionsQuery.isError ? (
              <p role="alert" className={styles.error}>
                {t("review.errorPredictions")}
              </p>
            ) : (
              <>
                {run.status === "queued" || run.status === "running" ? (
                  <p className={styles.hint}>{t("review.runningRefreshHint")}</p>
                ) : null}

                <SegmentationSummary
                  predictions={predictions}
                  opacity={maskOpacity}
                  onOpacity={(next) => {
                    setMaskOpacity(next);
                    setViewMode("highlights");
                  }}
                  showOpacityControl={false}
                  decodedMasks={decodedMasks}
                  selectedPredictionId={selectedPredictionId}
                  onSelectPrediction={setSelectedPredictionId}
                />

                {orderedPredictions.length === 0 ? (
                  <p className={styles.hint}>
                    {isVideoMode ? t("review.noDetectionsFrame") : t("review.noDetectionsPhoto")}
                  </p>
                ) : (
                  <ul className={styles.cards} aria-label={t("review.detectedDetailsAria")}>
                    {marked.map(({ mark, item }) => {
                      const label = currentLabel(item);
                      const share = label ? (materialShares.get(label) ?? null) : null;
                      return (
                        <li key={item.id}>
                          <PredictionCard
                            prediction={item}
                            mark={mark}
                            canReview={canReview}
                            decodedMask={decodedMasks.get(item.id)}
                            materialShare={share}
                            selected={selectedPredictionId === item.id}
                            onSelect={() =>
                              setSelectedPredictionId((cur) => (cur === item.id ? null : item.id))
                            }
                          />
                        </li>
                      );
                    })}
                  </ul>
                )}
              </>
            )}

            <AddedList reviews={reviews} />
            {canReview ? (
              <details className={styles.history}>
                <summary>{t("review.addedMissedSummary")}</summary>
                <AddDetectionForm
                  mediaId={m.id}
                  defaultType={
                    run?.tasks.includes("instance") && !run.tasks.includes("region")
                      ? "instance"
                      : "region"
                  }
                  labels={taxonomyClasses(t).map((c) => c.code)}
                  taxonomy={run ? `${run.model.taxonomy_id} ${run.model.taxonomy_version}` : null}
                  draft={draft}
                  onDraft={setDraft}
                  drawing={drawing}
                  onDrawing={setDrawing}
                />
              </details>
            ) : null}
          </div>
        </div>
      </div>
    </Section>
  );
}
