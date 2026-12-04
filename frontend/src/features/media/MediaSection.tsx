import { useId, useRef } from "react";

import type { Media } from "../../api/types";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { dateTime } from "../common/format";
import { PagedTable, Section } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { MediaGallery } from "./MediaGallery";
import styles from "./media.module.css";
import { shownState, useMediaList, type Shown } from "./queries";
import { acceptedFor, useUploads } from "./useUploads";
import type { Phase, Target, Transport } from "./uploader";

const SHOWN: Record<Shown, string> = {
  pending: "Pending upload",
  processing: "Processing",
  ready: "Ready",
  failed: "Failed",
  expired: "Expired",
  cancelled: "Cancelled",
};

const PHASE: Record<Phase, string> = {
  queued: "Waiting",
  hashing: "Checking file",
  requesting: "Preparing",
  uploading: "Uploading",
  completing: "Verifying",
  processing: "Processing",
  ready: "Ready",
  failed: "Failed",
  expired: "Expired",
  cancelled: "Cancelled",
};

const kb = (n: number) =>
  n >= 1024 * 1024
    ? `${(n / 1024 / 1024).toFixed(1)} MB`
    : `${Math.max(1, Math.round(n / 1024))} KB`;

/** Media of an inspection (images) or a load (documents), with a direct-to-storage uploader. */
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
  /** Show the media as a gallery of photographs; ready ones open with this callback. */
  onOpen?: (media: Media) => void;
  /** The photograph open in a viewer, marked in the gallery. */
  selectedId?: string | null;
}) {
  const { orgId } = useOrg();
  const media = useMediaList(orgId, target);
  const uploads = useUploads({
    orgId,
    target,
    ...(transport ? { transport } : {}),
    ...(pollMs === undefined ? {} : { pollMs }),
  });
  const input = useRef<HTMLInputElement>(null);
  const inputId = useId();
  const accept = acceptedFor(target).join(",") + ",.heic";
  const uploading = canUpload && !closedReason;

  return (
    <Section title={title}>
      {uploading ? (
        <div className={styles.picker}>
          <label htmlFor={inputId} className="visually-hidden">
            Choose files to upload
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
              e.target.value = ""; // the same file can be chosen again
            }}
          />
          <Button onClick={() => input.current?.click()}>
            {"inspectionId" in target ? "Add photos" : "Add documents"}
          </Button>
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
        <ul className={styles.items} aria-label="Uploads in this session">
          {uploads.items.map((item) => (
            <li key={item.id} className={styles.item}>
              <div className={styles.itemHead}>
                <strong>{item.name}</strong>
                <Badge>{PHASE[item.phase]}</Badge>
                <span className={styles.size}>{kb(item.size)}</span>
              </div>
              {item.phase === "uploading" || item.phase === "completing" ? (
                <progress
                  max={item.size}
                  value={Math.min(item.loaded, item.size)}
                  aria-label={`Upload progress for ${item.name}`}
                />
              ) : null}
              {item.error ? (
                <p role="alert" className={styles.itemError}>
                  {item.error}
                </p>
              ) : null}
              <div className={styles.itemActions}>
                {["queued", "hashing", "requesting", "uploading"].includes(item.phase) ? (
                  <Button variant="secondary" onClick={() => void uploads.cancel(item.id)}>
                    Cancel {item.name}
                  </Button>
                ) : null}
                {item.phase === "failed" && item.retriable ? (
                  <Button variant="secondary" onClick={() => uploads.retry(item.id)}>
                    Retry {item.name}
                  </Button>
                ) : null}
                {["failed", "expired", "cancelled", "ready"].includes(item.phase) ? (
                  <Button variant="secondary" onClick={() => uploads.dismiss(item.id)}>
                    Dismiss {item.name}
                  </Button>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      ) : null}
      {onOpen ? (
        <MediaGallery
          query={media}
          label={title}
          stateText={SHOWN}
          selectedId={selectedId}
          onOpen={onOpen}
        />
      ) : (
        <PagedTable
          query={media}
          caption={title}
          rowKey={(m: Media) => m.id}
          empty={{ title: "Nothing attached yet" }}
          columns={[
            {
              header: "File",
              cell: (m: Media) => (
                <span className={styles.file}>
                  {m.thumbnail_url ? (
                    <img src={m.thumbnail_url} alt="" width={48} height={48} />
                  ) : null}
                  {m.original_filename ?? m.kind}
                </span>
              ),
            },
            { header: "Type", cell: (m: Media) => m.content_type },
            { header: "Size", cell: (m: Media) => kb(m.byte_size) },
            { header: "State", cell: (m: Media) => <Badge>{SHOWN[shownState(m)]}</Badge> },
            { header: "Added", cell: (m: Media) => dateTime(m.created_at) },
          ]}
        />
      )}
    </Section>
  );
}
