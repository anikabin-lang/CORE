import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useRef } from "react";

import type { Media, ModelRun } from "../../api/types";
import { Badge, StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SourceBadge } from "../../components/MockBadge";
import { useI18n } from "../../i18n/I18nProvider";
import { formatTimestampMs } from "../common/format";
import { orgKey } from "../organizations/queries";

import { DrawLayer } from "./DrawLayer";
import { clampBox, currentLabel, humanLabel, type Box } from "./geometry";
import type { DecodedMask } from "./maskCache";
import { Overlay } from "./Overlay";
import type { Prediction } from "./queries";
import styles from "./review.module.css";
import { classOf } from "./taxonomy";
import { exactPct } from "./viewerLogic";

export type ViewMode = "highlights" | "original";
export type Zoom = 1 | 1.5 | 2;
const ZOOM_LEVELS: readonly Zoom[] = [1, 1.5, 2];

function active(on: boolean, base: string | undefined, activeClass: string | undefined): string {
  return on ? `${base} ${activeClass}` : `${base}`;
}

function withTimestamp(text: string, ts: string | null): string {
  return ts ? `${text} · ${ts}` : text;
}

function RunBadges({ run }: { run: ModelRun }) {
  const { formatDateTime, localizeStatus } = useI18n();
  return (
    <>
      <StatusBadge status={run.status} />
      {run.source === "mock" ? (
        <SourceBadge source="mock" />
      ) : (
        <Badge tone="success">{localizeStatus("live")}</Badge>
      )}
      <span className={styles.mono}>
        {run.model.name} {run.model.version} · {formatDateTime(run.finished_at ?? run.queued_at)}
      </span>
    </>
  );
}

function RunSelect({
  runs,
  value,
  onSelect,
}: {
  runs: ModelRun[];
  value: string;
  onSelect: (runId: string) => void;
}) {
  const { t } = useI18n();
  return (
    <label className={styles.runSelectLabel}>
      <span className={styles.mono}>{t("review.selectRunLabel")}</span>
      <select
        className={styles.runSelect}
        aria-label={t("review.selectRunAria")}
        value={value}
        onChange={(e) => onSelect(e.target.value)}
      >
        {runs.map((r) => (
          <option key={r.id} value={r.id}>
            {r.model.name} {r.model.version} (
            {r.source === "mock" ? t("review.mockSourceShort") : t("review.liveSourceShort")})
          </option>
        ))}
      </select>
    </label>
  );
}

/** The title row: what is open, where it sits in the set, which model run, and Close. */
export function ViewerHeader({
  headingRef,
  title,
  video,
  index,
  total,
  frameTs,
  run,
  runs,
  onSelectRun,
  onClose,
}: {
  headingRef: React.RefObject<HTMLHeadingElement | null>;
  title: string;
  video: boolean;
  index: number;
  total: number;
  frameTs: string | null;
  run: ModelRun | null;
  runs: ModelRun[];
  onSelectRun?: (runId: string) => void;
  onClose: () => void;
}) {
  const { t, formatNumber } = useI18n();
  const position = { current: formatNumber(index + 1), total: formatNumber(total) };
  const counter = video
    ? withTimestamp(t("review.frameCounter", position), frameTs)
    : t("review.photoCounter", position);
  return (
    <div className={styles.viewerHead}>
      <div className={styles.viewerTitleGroup}>
        <h3 ref={headingRef} tabIndex={-1}>
          {title}
        </h3>
        <span className={styles.mono}>{counter}</span>
        {run ? <RunBadges run={run} /> : null}
      </div>
      <div className={styles.buttons}>
        {runs.length > 1 && onSelectRun ? (
          <RunSelect runs={runs} value={run?.id ?? ""} onSelect={onSelectRun} />
        ) : null}
        <Button variant="secondary" onClick={onClose}>
          {t("common.close")}
        </Button>
      </div>
    </div>
  );
}

function SegButton({
  on,
  onClick,
  children,
}: {
  on: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-pressed={on}
      className={active(on, styles.segButton, styles.segButtonActive)}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

/** Original / highlights, the highlight opacity and the zoom level. */
export function ViewerToolbar({
  viewMode,
  onViewMode,
  opacity,
  onOpacity,
  zoom,
  onZoom,
}: {
  viewMode: ViewMode;
  onViewMode: (mode: ViewMode) => void;
  opacity: number;
  onOpacity: (value: number) => void;
  zoom: Zoom;
  onZoom: (zoom: Zoom) => void;
}) {
  const { t } = useI18n();
  const opacityId = useId();
  return (
    <div className={styles.toolbar} role="toolbar" aria-label={t("review.controlsToolbarAria")}>
      <div className={styles.segmented} role="group" aria-label={t("review.viewModeAria")}>
        <SegButton on={viewMode === "original"} onClick={() => onViewMode("original")}>
          {t("review.modeOriginal")}
        </SegButton>
        <SegButton on={viewMode === "highlights"} onClick={() => onViewMode("highlights")}>
          {t("review.modeHighlights")}
        </SegButton>
      </div>

      <label htmlFor={opacityId} className={styles.toolbarSlider}>
        <span>{t("review.opacityLabel", { pct: Math.round(opacity * 100) })}</span>
        <input
          id={opacityId}
          type="range"
          min={10}
          max={90}
          value={Math.round(opacity * 100)}
          disabled={viewMode === "original"}
          aria-label={t("review.opacityAria")}
          onChange={(e) => onOpacity(Number(e.target.value) / 100)}
        />
      </label>

      <div className={styles.segmented} role="group" aria-label={t("review.zoomAria")}>
        {ZOOM_LEVELS.map((level) => (
          <SegButton key={level} on={zoom === level} onClick={() => onZoom(level)}>
            {level === 1 ? t("review.zoomFit") : `${Math.round(level * 100)}%`}
          </SegButton>
        ))}
      </div>
    </div>
  );
}

/** The photograph with its overlay, and the drawing layer while an outline is being added. */
export function ViewerStage({
  src,
  title,
  zoom,
  drawing,
  interactive,
  imgRef,
  onClick,
  overlay,
  draft,
  onDraft,
  onDrawEnd,
}: {
  src: string | null;
  title: string;
  zoom: Zoom;
  drawing: boolean;
  interactive: boolean;
  imgRef: React.RefObject<HTMLImageElement | null>;
  onClick: (e: React.MouseEvent<HTMLDivElement>) => void;
  overlay: Omit<React.ComponentProps<typeof Overlay>, "draft">;
  draft: Box | null;
  onDraft: (box: Box) => void;
  onDrawEnd: () => void;
}) {
  const { t } = useI18n();
  const classes = [
    styles.stage,
    drawing ? styles.stageDrawing : "",
    interactive ? styles.stageInteractive : "",
  ];
  return (
    <div className={styles.stageViewport}>
      <div
        className={classes.filter(Boolean).join(" ")}
        style={{ width: zoom === 1 ? "100%" : `${Math.round(zoom * 100)}%` }}
        onClick={onClick}
      >
        {src ? (
          <>
            <img
              ref={imgRef}
              src={src}
              alt={t("review.stageImgAlt", { title })}
              decoding="async"
              className={styles.image}
            />
            <Overlay {...overlay} draft={drawing ? draft : null} />
            {drawing ? (
              <DrawLayer
                box={draft}
                onChange={(next) => onDraft(clampBox(next))}
                onEnd={onDrawEnd}
              />
            ) : null}
          </>
        ) : (
          <p className={styles.noImage}>{t("review.previewUnavailable")}</p>
        )}
      </div>
    </div>
  );
}

/** What is selected, or the note shown after a click that hit nothing. */
export function SelectionStatus({
  prediction,
  decodedMask,
  notice,
  onClear,
}: {
  prediction: Prediction | null;
  decodedMask: DecodedMask | undefined;
  notice: string | null;
  onClear: () => void;
}) {
  const { t } = useI18n();
  if (!prediction) {
    return notice ? (
      <p className={styles.small} role="status">
        {notice}
      </p>
    ) : null;
  }
  const label = currentLabel(prediction);
  const cls = classOf(label, t);
  const pct = exactPct(prediction, decodedMask);
  return (
    <div className={styles.selectionPill} role="status" aria-live="polite">
      <span
        className={styles.swatch}
        style={{ backgroundColor: cls?.colour ?? "var(--concrete-500)" }}
        aria-hidden="true"
      />
      <span>
        <strong>{cls?.name ?? humanLabel(label)}</strong>
        {pct !== null ? t("review.selectedPhotoPct", { pct: pct.toFixed(1) }) : ""}
      </span>
      <button type="button" className={styles.clearLink} onClick={onClear}>
        {t("review.clearSelection")}
      </button>
    </div>
  );
}

function ThumbStatus({
  orgId,
  run,
  item,
  current,
}: {
  orgId: string;
  run: ModelRun | null;
  item: Media;
  current: { mediaId: string; predictions: Prediction[] };
}) {
  const { t, formatNumber } = useI18n();
  const queryClient = useQueryClient();
  let cached: Prediction[] | undefined;
  if (item.id === current.mediaId) cached = current.predictions;
  else if (run) {
    cached = queryClient.getQueryData<Prediction[]>(
      orgKey(orgId, "predictions", "by-photo", run.id, item.id),
    );
  }
  const reviewable = (cached ?? []).filter((p) => p.type !== "composition");
  const reviewed = reviewable.filter((p) => p.review_status !== "unreviewed").length;
  const showCount = cached !== undefined && reviewable.length > 0;
  return (
    <span className={styles.thumbSubstatus}>
      {run ? t("review.analysedStatus") : t("review.readyStatus")}
      {showCount
        ? t("review.reviewedCountSub", {
            reviewed: formatNumber(reviewed),
            total: formatNumber(reviewable.length),
          })
        : ""}
    </span>
  );
}

function Thumb({
  item,
  position,
  isCurrent,
  video,
  failed,
  onSelect,
  status,
}: {
  item: Media;
  position: number;
  isCurrent: boolean;
  video: boolean;
  failed: boolean;
  onSelect: () => void;
  status: React.ReactNode;
}) {
  const { t, formatNumber, localizeStatus } = useI18n();
  const ts = video ? formatTimestampMs(item.frame_timestamp_ms) : null;
  const label =
    ts !== null
      ? t("review.frameLabel", { n: formatNumber(position + 1) })
      : (item.original_filename ?? t("review.photoLabel", { n: formatNumber(position + 1) }));
  const image = item.thumbnail_url ?? item.preview_url;
  return (
    <li>
      <button
        type="button"
        aria-pressed={isCurrent}
        className={active(isCurrent, styles.thumbButton, styles.thumbButtonActive)}
        onClick={onSelect}
      >
        {image ? (
          <img src={image} alt="" loading="lazy" decoding="async" className={styles.thumbImg} />
        ) : (
          <span className={styles.thumbPlaceholder} aria-hidden="true">
            #{position + 1}
          </span>
        )}
        <span className={styles.thumbMeta}>
          {ts ? <span className={styles.timeBadge}>{ts}</span> : null}
          <span className={styles.thumbName}>{label}</span>
          {failed ? <Badge tone="danger">{localizeStatus("failed")}</Badge> : status}
        </span>
      </button>
    </li>
  );
}

/** Previous / next, and a strip of thumbnails to jump to any photograph or frame. */
export function Filmstrip({
  orgId,
  photos,
  index,
  video,
  frameTs,
  failedInputIds,
  run,
  currentPredictions,
  onSelectPhoto,
}: {
  orgId: string;
  photos: Media[];
  index: number;
  video: boolean;
  frameTs: string | null;
  failedInputIds?: Set<string>;
  run: ModelRun | null;
  currentPredictions: Prediction[];
  onSelectPhoto: (mediaId: string) => void;
}) {
  const { t, formatNumber } = useI18n();
  const current = photos[index]!;
  const counter = video
    ? withTimestamp(
        t("review.frameSlashCounter", {
          current: formatNumber(index + 1),
          total: formatNumber(photos.length),
        }),
        frameTs,
      )
    : `${formatNumber(index + 1)} / ${formatNumber(photos.length)}`;
  return (
    <div
      className={styles.filmstripWrap}
      aria-label={video ? t("review.videoTimelineAria") : t("review.photoNavAria")}
    >
      <div className={styles.filmstripBar}>
        <Button
          variant="secondary"
          disabled={index <= 0}
          onClick={() => index > 0 && onSelectPhoto(photos[index - 1]!.id)}
        >
          {video ? t("review.prevFrame") : t("review.prevPhoto")}
        </Button>
        <span className={styles.mono}>{counter}</span>
        <Button
          variant="secondary"
          disabled={index >= photos.length - 1}
          onClick={() => index < photos.length - 1 && onSelectPhoto(photos[index + 1]!.id)}
        >
          {video ? t("review.nextFrame") : t("review.nextPhoto")}
        </Button>
      </div>
      <ul
        className={styles.filmstrip}
        aria-label={video ? t("review.extractedFramesListAria") : t("review.photosListAria")}
      >
        {photos.map((item, i) => (
          <Thumb
            key={item.id}
            item={item}
            position={i}
            isCurrent={item.id === current.id}
            video={video}
            failed={Boolean(failedInputIds?.has(item.id))}
            onSelect={() => onSelectPhoto(item.id)}
            status={
              <ThumbStatus
                orgId={orgId}
                run={run}
                item={item}
                current={{ mediaId: current.id, predictions: currentPredictions }}
              />
            }
          />
        ))}
      </ul>
    </div>
  );
}

/** The source video, parked at the timestamp of the extracted frame being viewed. */
export function VideoPanel({
  video,
  frameMs,
  frameKey,
  frameCount,
}: {
  video: Media;
  frameMs: number | null;
  frameKey: string;
  frameCount: number;
}) {
  const { t, formatNumber } = useI18n();
  const player = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    const el = player.current;
    if (!el || frameMs === null) return;
    if (el.readyState >= 1) el.currentTime = frameMs / 1000;
  }, [frameKey, frameMs]);

  const duration = video.duration_ms ? formatTimestampMs(video.duration_ms) : null;
  const source = video.preview_url ?? video.download_url;
  return (
    <section className={styles.videoPanel} aria-label={t("review.sourceVideoAria")}>
      <div className={styles.videoHead}>
        <strong>{t("review.sourceVideoTitle")}</strong>
        <span className={styles.mono}>
          {duration ? t("review.sourceVideoDuration", { duration }) : ""}
          {frameCount === 1
            ? t("review.sourceVideoMetaSingle")
            : t("review.sourceVideoMeta", { count: formatNumber(frameCount) })}
        </span>
      </div>
      {source ? (
        <video
          ref={player}
          className={styles.videoPlayer}
          controls
          preload="metadata"
          poster={video.thumbnail_url ?? undefined}
          src={source}
        />
      ) : (
        <p className={styles.hint}>{t("review.sourceVideoUnavailable")}</p>
      )}
    </section>
  );
}
