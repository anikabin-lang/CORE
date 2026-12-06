import { useId, useRef, useState } from "react";

import type { Media } from "../../api/types";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { useI18n } from "../../i18n/I18nProvider";
import { formatTimestampMs } from "../common/format";
import { PagedTable, Section } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { MediaGallery } from "./MediaGallery";
import styles from "./media.module.css";
import { shownState, useMediaList, type Shown } from "./queries";
import { acceptedFor, useUploads } from "./useUploads";
import type { Phase, Target, Transport, UploadItem } from "./uploader";

const formatSize = (n: number) =>
  n >= 1024 * 1024
    ? `${(n / 1024 / 1024).toFixed(1)} MB`
    : `${Math.max(1, Math.round(n / 1024))} KB`;

const formatDur = (sec: number) => formatTimestampMs(sec * 1000) ?? "00:00";

const CANCELLABLE: Phase[] = ["queued", "hashing", "requesting", "uploading"];
const DISMISSIBLE: Phase[] = ["failed", "expired", "cancelled", "ready"];

function UploadHead({ item, phaseLabel }: { item: UploadItem; phaseLabel: string }) {
  const { t } = useI18n();
  const video = item.kind === "video";
  const label =
    item.phase === "processing" && video ? t("media.phases.processingVideo") : phaseLabel;
  return (
    <div className={styles.itemHead}>
      <strong>{item.name}</strong>
      {video ? <Badge tone="info">{t("media.videoBadge")}</Badge> : null}
      <Badge>{label}</Badge>
      <span className={styles.size}>
        {formatSize(item.size)}
        {item.durationSec !== undefined ? ` · ${formatDur(item.durationSec)}` : ""}
      </span>
    </div>
  );
}

/** Progress, video preview and the outcome of one upload. */
function UploadDetails({ item }: { item: UploadItem }) {
  const { t, formatNumber } = useI18n();
  const video = item.kind === "video";
  const transferring = item.phase === "uploading" || item.phase === "completing";
  const extractedHint =
    item.frameCount === 1
      ? t("media.extractedReadyHint", { count: formatNumber(1) })
      : t("media.extractedReadyHintPlural", { count: formatNumber(item.frameCount ?? 0) });
  return (
    <>
      {video && item.previewUrl ? (
        <video
          src={item.previewUrl}
          controls
          muted
          playsInline
          preload="metadata"
          className={styles.videoPreview}
          aria-label={t("media.videoPreviewAria", { name: item.name })}
        />
      ) : null}
      {transferring ? (
        <progress
          max={item.size}
          value={Math.min(item.loaded, item.size)}
          aria-label={t("media.progressAria", { name: item.name })}
        />
      ) : null}
      {video && item.phase === "processing" ? (
        <p className={styles.videoStatus}>{t("media.extractingHint")}</p>
      ) : null}
      {video && item.phase === "ready" && item.frameCount !== undefined ? (
        <p className={styles.videoStatus}>{extractedHint}</p>
      ) : null}
      {item.error ? (
        <p role="alert" className={styles.itemError}>
          {item.error}
        </p>
      ) : null}
    </>
  );
}

function UploadActions({
  item,
  onCancel,
  onRetry,
  onDismiss,
}: {
  item: UploadItem;
  onCancel: () => void;
  onRetry: () => void;
  onDismiss: () => void;
}) {
  const { t } = useI18n();
  const name = item.name;
  return (
    <div className={styles.itemActions}>
      {CANCELLABLE.includes(item.phase) ? (
        <Button variant="secondary" onClick={onCancel}>
          {t("media.cancelItem", { name })}
        </Button>
      ) : null}
      {item.phase === "failed" && item.retriable ? (
        <Button variant="secondary" onClick={onRetry}>
          {t("media.retryItem", { name })}
        </Button>
      ) : null}
      {DISMISSIBLE.includes(item.phase) ? (
        <Button variant="secondary" onClick={onDismiss}>
          {t("media.dismissItem", { name })}
        </Button>
      ) : null}
    </div>
  );
}

/** One file in this session's uploads: its progress, its outcome and what can be done next. */
function UploadRow({
  item,
  phaseLabel,
  onCancel,
  onRetry,
  onDismiss,
}: {
  item: UploadItem;
  phaseLabel: string;
  onCancel: () => void;
  onRetry: () => void;
  onDismiss: () => void;
}) {
  return (
    <li className={styles.item}>
      <UploadHead item={item} phaseLabel={phaseLabel} />
      <UploadDetails item={item} />
      <UploadActions item={item} onCancel={onCancel} onRetry={onRetry} onDismiss={onDismiss} />
    </li>
  );
}

export function MediaSection({
  target,
  canUpload,
  closedReason,
  title,
  transport,
  pollMs,
  onOpen,
  selectedId,
}: {
  target: Target;
  canUpload: boolean;
  /** Why uploading is unavailable although the person may write (for example, the inspection is closed). */
  closedReason?: string | null;
  title: string;
  transport?: Transport;
  pollMs?: number;
  /** Show the media as a gallery; ready photos and processed videos open with this callback. */
  onOpen?: (media: Media) => void;
  /** The asset open in the workbench, marked in the gallery. */
  selectedId?: string | null;
}) {
  const { orgId } = useOrg();
  const { t, formatDateTime } = useI18n();
  const media = useMediaList(orgId, target);
  const uploads = useUploads({
    orgId,
    target,
    ...(transport ? { transport } : {}),
    ...(pollMs === undefined ? {} : { pollMs }),
  });
  const input = useRef<HTMLInputElement>(null);
  const inputId = useId();
  const [dragging, setDragging] = useState(false);
  const isInspection = "inspectionId" in target;
  const accept =
    acceptedFor(target).join(",") +
    (isInspection ? ",.jpg,.jpeg,.png,.webp,.heic,.mp4,.mov" : ",.jpg,.jpeg,.png,.webp,.heic,.pdf");
  const uploading = canUpload && !closedReason;

  const shownLabels: Record<Shown, string> = {
    pending: t("media.shownStates.pending"),
    processing: t("media.shownStates.processing"),
    ready: t("media.shownStates.ready"),
    failed: t("media.shownStates.failed"),
    expired: t("media.shownStates.expired"),
    cancelled: t("media.shownStates.cancelled"),
  };

  const phaseLabels: Record<Phase, string> = {
    queued: t("media.phases.queued"),
    hashing: t("media.phases.hashing"),
    requesting: t("media.phases.requesting"),
    uploading: t("media.phases.uploading"),
    completing: t("media.phases.completing"),
    processing: t("media.phases.processing"),
    ready: t("media.phases.ready"),
    failed: t("media.phases.failed"),
    expired: t("media.phases.expired"),
    cancelled: t("media.phases.cancelled"),
  };

  return (
    <Section title={title}>
      {uploading ? (
        <div
          className={`${styles.dropzone} ${dragging ? styles.dropzoneActive : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            if (!dragging) setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            const dropped = Array.from(e.dataTransfer?.files ?? []);
            if (dropped.length > 0) uploads.add(dropped);
          }}
        >
          <div className={styles.picker}>
            <label htmlFor={inputId} className="visually-hidden">
              {t("media.chooseFilesLabel")}
            </label>
            <input
              ref={input}
              id={inputId}
              type="file"
              multiple
              accept={accept}
              className="visually-hidden"
              onChange={(e) => {
                uploads.add(Array.from(e.target.files ?? []));
                e.target.value = "";
              }}
            />
            <Button onClick={() => input.current?.click()}>
              {isInspection ? t("media.addMediaButton") : t("media.addDocumentsButton")}
            </Button>
          </div>
          {isInspection ? (
            <div className={styles.dropDetails}>
              <p className={styles.dropHint}>{t("media.dropHintInspection")}</p>
              <ul className={styles.formatList} aria-label={t("media.acceptedFormatsLabel")}>
                <li>
                  <strong>{t("media.formatPhotosLabel")}</strong> {t("media.formatPhotosValue")}
                </li>
                <li>
                  <strong>{t("media.formatVideosLabel")}</strong> {t("media.formatVideosValue")}
                </li>
              </ul>
              <p className={styles.dropAiNote}>{t("media.dropAiNote")}</p>
            </div>
          ) : (
            <p className={styles.dropHint}>{t("media.dropHintLoad")}</p>
          )}
        </div>
      ) : null}
      {canUpload && closedReason ? <p>{closedReason}</p> : null}
      {uploads.refused.length > 0 ? (
        <ul role="alert" className={styles.refused}>
          {uploads.refused.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      ) : null}
      {uploads.items.length > 0 ? (
        <ul className={styles.items} aria-label={t("media.sessionUploadsLabel")} aria-live="polite">
          {uploads.items.map((item) => (
            <UploadRow
              key={item.id}
              item={item}
              phaseLabel={phaseLabels[item.phase]}
              onCancel={() => void uploads.cancel(item.id)}
              onRetry={() => uploads.retry(item.id)}
              onDismiss={() => uploads.dismiss(item.id)}
            />
          ))}
        </ul>
      ) : null}
      {onOpen ? (
        <MediaGallery
          query={media}
          label={isInspection ? t("media.galleryAriaLabel") : title}
          stateText={shownLabels}
          selectedId={selectedId}
          onOpen={onOpen}
        />
      ) : (
        <PagedTable
          query={media}
          caption={title}
          rowKey={(m: Media) => m.id}
          empty={{ title: t("media.nothingAttached") }}
          columns={[
            {
              header: t("media.fileCol"),
              cell: (m: Media) => (
                <span className={styles.file}>
                  {m.thumbnail_url ? (
                    <img src={m.thumbnail_url} alt="" width={48} height={48} />
                  ) : null}
                  {m.original_filename ?? m.kind}
                </span>
              ),
            },
            { header: t("media.typeCol"), cell: (m: Media) => m.content_type },
            { header: t("media.sizeCol"), cell: (m: Media) => formatSize(m.byte_size) },
            {
              header: t("media.stateCol"),
              cell: (m: Media) => <Badge>{shownLabels[shownState(m)]}</Badge>,
            },
            { header: t("media.addedCol"), cell: (m: Media) => formatDateTime(m.created_at) },
          ]}
        />
      )}
    </Section>
  );
}
