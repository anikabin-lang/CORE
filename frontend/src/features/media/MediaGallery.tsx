import type { InfiniteData, UseInfiniteQueryResult } from "@tanstack/react-query";

import type { Media } from "../../api/types";
import { Badge, toneOf } from "../../components/Badge";
import { Button } from "../../components/Button";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import { useI18n } from "../../i18n/I18nProvider";
import { formatTimestampMs } from "../common/format";

import styles from "./media.module.css";
import { shownState, type Shown } from "./queries";

/** The DOM id of a media tile, so the viewer can give focus back to it. */
export const tileId = (mediaId: string) => `photo-tile-${mediaId}`;

/** A photograph or extracted video can be opened once its preview/frames exist. */
export const canOpen = (m: Media) =>
  shownState(m) === "ready" &&
  ((m.kind === "image" && Boolean(m.preview_url)) ||
    (m.kind === "video" && (m.frame_count ?? 0) > 0));

function visibleDurationMs(ms: number | null | undefined): string | null {
  if (ms === null || ms === undefined || ms <= 0) return null;
  return formatTimestampMs(ms);
}

/**
 * Thumbnails of an inspection's uploaded photographs and videos; child frames extracted
 * from a video open seamlessly via their parent video tile inside the Workbench.
 */
export function MediaGallery({
  query,
  label,
  stateText,
  selectedId,
  onOpen,
}: {
  query: UseInfiniteQueryResult<InfiniteData<{ items: Media[]; next_cursor: string | null }>>;
  label: string;
  stateText: Record<Shown, string>;
  selectedId?: string | null | undefined;
  onOpen: (media: Media) => void;
}) {
  const { t, formatNumber } = useI18n();
  const whyNot: Partial<Record<Shown, string>> = {
    pending: t("media.shownStates.waitingUpload"),
    processing: t("media.shownStates.preparingPreview"),
    failed: t("media.shownStates.processingFailed"),
    expired: t("media.shownStates.uploadClosed"),
    cancelled: t("media.shownStates.uploadCancelled"),
  };

  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const allItems = query.data.pages.flatMap((p) => p.items);
  // Child frames live inside their parent video's timeline in the Workbench, keeping the gallery clean.
  const topLevel = allItems.filter((m) => !m.parent_media_id);
  if (topLevel.length === 0) return <EmptyState title={t("media.nothingAttached")} />;

  return (
    <>
      <ul className={styles.gallery} aria-label={label}>
        {topLevel.map((m) => {
          const shown = shownState(m);
          const isVideo = m.kind === "video";
          const name =
            m.original_filename ?? (isVideo ? t("media.videoFallback") : t("media.photoFallback"));
          const dur = isVideo ? visibleDurationMs(m.duration_ms) : null;
          const isSelected =
            selectedId === m.id ||
            allItems.some((c) => c.id === selectedId && c.parent_media_id === m.id);
          const statusWord =
            isVideo && shown === "processing"
              ? t("media.shownStates.extracting")
              : stateText[shown];

          const body = (
            <>
              <span className={styles.thumb}>
                {m.thumbnail_url && shown === "ready" ? (
                  <img src={m.thumbnail_url} alt="" loading="lazy" decoding="async" />
                ) : (
                  <span className={styles.noThumb}>
                    {isVideo && shown === "processing"
                      ? t("media.shownStates.extractingEllipsis")
                      : (whyNot[shown] ?? t("media.shownStates.noPreview"))}
                  </span>
                )}
              </span>
              <span className={styles.tileMeta}>
                <span className={styles.tileName}>{name}</span>
                {isVideo ? <Badge tone="info">{t("media.videoBadge")}</Badge> : null}
                <Badge tone={toneOf(shown)}>{statusWord}</Badge>
                {isVideo && shown === "ready" ? (
                  <span className={styles.videoMeta}>
                    {dur ? `${dur} · ` : ""}
                    {m.frame_count === 1
                      ? t("media.framesCount", { count: formatNumber(1) })
                      : t("media.framesCountPlural", { count: formatNumber(m.frame_count ?? 0) })}
                  </span>
                ) : null}
              </span>
            </>
          );
          return (
            <li key={m.id} className={styles.tile}>
              {canOpen(m) ? (
                <button
                  type="button"
                  id={tileId(m.id)}
                  className={styles.tileButton}
                  aria-label={t("media.openMediaAria", { name })}
                  aria-current={isSelected ? "true" : undefined}
                  onClick={() => onOpen(m)}
                >
                  {body}
                </button>
              ) : (
                <div className={styles.tileStatic}>{body}</div>
              )}
            </li>
          );
        })}
      </ul>
      {query.hasNextPage ? (
        <div className={styles.more}>
          <Button
            variant="secondary"
            busy={query.isFetchingNextPage}
            onClick={() => void query.fetchNextPage()}
          >
            {t("common.loadMore")}
          </Button>
        </div>
      ) : null}
    </>
  );
}
