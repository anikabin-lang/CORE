import type { InfiniteData, UseInfiniteQueryResult } from "@tanstack/react-query";

import type { Media } from "../../api/types";
import { Badge, toneOf } from "../../components/Badge";
import { Button } from "../../components/Button";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";

import styles from "./media.module.css";
import { shownState, type Shown } from "./queries";

/** The DOM id of a photograph's tile, so the viewer can give focus back to it. */
export const tileId = (mediaId: string) => `photo-tile-${mediaId}`;

/** A photograph can be opened once its preview exists. */
export const canOpen = (m: Media) =>
  m.kind === "image" && shownState(m) === "ready" && Boolean(m.preview_url);

const WHY_NOT: Partial<Record<Shown, string>> = {
  pending: "Waiting for the upload to finish",
  processing: "Preview is being prepared",
  failed: "No preview: processing failed",
  expired: "Upload window closed",
  cancelled: "Upload cancelled",
};

/** Thumbnails of an inspection's photographs; ready ones open the viewer. */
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
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const items = query.data.pages.flatMap((p) => p.items);
  if (items.length === 0) return <EmptyState title="Nothing attached yet" />;
  return (
    <>
      <ul className={styles.gallery} aria-label={label}>
        {items.map((m) => {
          const shown = shownState(m);
          const name = m.original_filename ?? "Photograph";
          const body = (
            <>
              <span className={styles.thumb}>
                {m.thumbnail_url && shown === "ready" ? (
                  <img src={m.thumbnail_url} alt="" loading="lazy" />
                ) : (
                  <span className={styles.noThumb}>{WHY_NOT[shown] ?? "No preview"}</span>
                )}
              </span>
              <span className={styles.tileMeta}>
                <span className={styles.tileName}>{name}</span>
                <Badge tone={toneOf(shown)}>{stateText[shown]}</Badge>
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
                  aria-label={`Open ${name}`}
                  aria-current={selectedId === m.id ? "true" : undefined}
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
            Load more
          </Button>
        </div>
      ) : null}
    </>
  );
}
