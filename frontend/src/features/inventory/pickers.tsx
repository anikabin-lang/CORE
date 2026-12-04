import { useId, useState, type ReactNode } from "react";

import type { Media } from "../../api/types";
import { Badge, StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SelectField } from "../../components/Fields";
import { SourceBadge } from "../../components/MockBadge";
import { ErrorState, LoadingState } from "../../components/States";
import { dateTime } from "../common/format";
import { useInspections } from "../inspections/queries";
import { useOrg } from "../organizations/OrgContext";

import styles from "./inventory.module.css";
import {
  detectionLabel,
  isEligibleAddedReview,
  isEligiblePrediction,
  isUsablePhoto,
  useInspectionPhotos,
  useInspectionRuns,
  useMediaReviews,
  useRunInstances,
} from "./queries";
import { words } from "./vocabulary";

/** What a reviewed detection is sent as: exactly one of the two ids (D-028). */
export type DetectionRef = { prediction_id: string } | { review_id: string };

interface Paged<T> {
  isPending: boolean;
  isError: boolean;
  error: unknown;
  refetch: () => unknown;
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  fetchNextPage: () => unknown;
  data?: { pages: { items: T[] }[] } | undefined;
}
const rowsOf = <T,>(q: Paged<T>): T[] => q.data?.pages.flatMap((p) => p.items) ?? [];

/** Loading, error and "Load more" around a list a person picks from. */
function Pickable<T>({ query, children }: { query: Paged<T>; children: (rows: T[]) => ReactNode }) {
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  return (
    <>
      {children(rowsOf(query))}
      {query.hasNextPage ? (
        <Button
          variant="secondary"
          busy={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          Load more
        </Button>
      ) : null}
    </>
  );
}

function inspectionName(i: { level: string | null; zone_or_room: string | null; id: string }) {
  return [i.level, i.zone_or_room].filter(Boolean).join(" · ") || `Inspection ${i.id.slice(0, 8)}`;
}

/** The survey's inspections, as a select. Photographs and detections belong to one of them. */
export function InspectionSelect({
  surveyId,
  value,
  onChange,
}: {
  surveyId: string;
  value: string;
  onChange: (inspectionId: string) => void;
}) {
  const { orgId } = useOrg();
  const inspections = useInspections(orgId, { surveyId });
  if (inspections.isPending) return <LoadingState label="Loading inspections…" />;
  if (inspections.isError) {
    return <ErrorState error={inspections.error} onRetry={() => void inspections.refetch()} />;
  }
  const rows = rowsOf(inspections);
  if (rows.length === 0) {
    return (
      <p className={styles.notice}>
        This survey has no inspections yet. Photographs and detections are recorded in an inspection
        of the survey.
      </p>
    );
  }
  return (
    <SelectField label="Inspection" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">Choose an inspection</option>
      {rows.map((i) => (
        <option key={i.id} value={i.id}>
          {inspectionName(i)} ({i.status})
        </option>
      ))}
    </SelectField>
  );
}

function Thumb({ media }: { media: Media | undefined }) {
  return media?.thumbnail_url ? (
    <img className={styles.thumb} src={media.thumbnail_url} alt="" loading="lazy" />
  ) : (
    <span className={styles.thumb} aria-hidden="true" />
  );
}

const photoName = (m: Media | undefined, id: string) =>
  m?.original_filename ?? `Photograph ${id.slice(0, 8)}`;

/** Instance predictions of one run whose current review is accepted or corrected. */
function RunDetections({
  runId,
  photos,
  category,
  value,
  onChange,
}: {
  runId: string;
  photos: Map<string, Media>;
  category: string | undefined;
  value: DetectionRef | null;
  onChange: (ref: DetectionRef) => void;
}) {
  const { orgId } = useOrg();
  const name = useId();
  const predictions = useRunInstances(orgId, runId);
  const chosen = value && "prediction_id" in value ? value.prediction_id : null;
  return (
    <Pickable query={predictions}>
      {(rows) => {
        const eligible = rows.filter(
          (p) => isEligiblePrediction(p) && (!category || detectionLabel(p) === category),
        );
        const others = rows.length - eligible.length;
        return (
          <>
            {eligible.length === 0 ? (
              <p className={styles.notice}>
                No accepted or corrected component detections in this run yet. Review the detections
                in the inspection first; unreviewed and rejected detections cannot support an
                inventory item.
              </p>
            ) : (
              <ul className={styles.choices} aria-label="Reviewed detections">
                {eligible.map((p) => (
                  <li key={p.id}>
                    <label>
                      <input
                        type="radio"
                        name={name}
                        checked={chosen === p.id}
                        onChange={() => onChange({ prediction_id: p.id })}
                      />
                      <Thumb media={photos.get(p.media_asset_id)} />
                      <span className={styles.choiceText}>
                        <strong>{words(detectionLabel(p))}</strong>
                        <span className={styles.meta}>
                          {photoName(photos.get(p.media_asset_id), p.media_asset_id)}
                          {p.confidence !== null
                            ? ` · confidence ${p.confidence.toFixed(2)}`
                            : null}
                        </span>
                      </span>
                      <span className={styles.choiceBadges}>
                        <StatusBadge status={p.review_status} />
                        <SourceBadge source={p.source} />
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            )}
            {others > 0 ? (
              <p className={styles.meta}>
                {others} other component detection{others === 1 ? "" : "s"} listed here{" "}
                {others === 1 ? "is" : "are"} unreviewed or rejected
                {category ? `, or not a ${words(category)},` : ""} and cannot be used.
              </p>
            ) : null}
          </>
        );
      }}
    </Pickable>
  );
}

/** Components a reviewer added on one photograph (missed by the model). */
function AddedDetections({
  mediaId,
  category,
  value,
  onChange,
}: {
  mediaId: string;
  category: string | undefined;
  value: DetectionRef | null;
  onChange: (ref: DetectionRef) => void;
}) {
  const { orgId } = useOrg();
  const name = useId();
  const reviews = useMediaReviews(orgId, mediaId);
  const chosen = value && "review_id" in value ? value.review_id : null;
  return (
    <Pickable query={reviews}>
      {(rows) => {
        const added = rows.filter(
          (r) => isEligibleAddedReview(r) && (!category || r.corrected_label === category),
        );
        if (added.length === 0) {
          return (
            <p className={styles.notice}>
              No components were added by a reviewer on this photograph.
            </p>
          );
        }
        return (
          <ul className={styles.choices} aria-label="Added detections">
            {added.map((r) => (
              <li key={r.id}>
                <label>
                  <input
                    type="radio"
                    name={name}
                    checked={chosen === r.id}
                    onChange={() => onChange({ review_id: r.id })}
                  />
                  <span className={styles.choiceText}>
                    <strong>{words(r.corrected_label ?? "component")}</strong>
                    <span className={styles.meta}>Added {dateTime(r.created_at)}</span>
                  </span>
                  <Badge tone="info">added</Badge>
                </label>
              </li>
            ))}
          </ul>
        );
      }}
    </Pickable>
  );
}

/**
 * Finds a reviewed detection step by step, asking only for what the person opens:
 * inspection → model run → its reviewed component detections, or inspection →
 * photograph → components a reviewer added. Nothing is fetched per row up front.
 */
export function DetectionPicker({
  surveyId,
  category,
  value,
  onChange,
}: {
  surveyId: string;
  /** Offer only detections of this category (more evidence for an existing item). */
  category?: string;
  value: DetectionRef | null;
  onChange: (ref: DetectionRef | null) => void;
}) {
  const { orgId } = useOrg();
  const [inspectionId, setInspectionId] = useState("");
  const [kind, setKind] = useState<"model" | "added">("model");
  const [runId, setRunId] = useState("");
  const [mediaId, setMediaId] = useState("");
  const runs = useInspectionRuns(orgId, inspectionId);
  const photosQuery = useInspectionPhotos(orgId, inspectionId);
  const photoRows = rowsOf(photosQuery).filter(isUsablePhoto);
  const photos = new Map(photoRows.map((m) => [m.id, m]));
  const group = useId();

  const reset = () => onChange(null);
  return (
    <div className={styles.stack}>
      <InspectionSelect
        surveyId={surveyId}
        value={inspectionId}
        onChange={(id) => {
          setInspectionId(id);
          setRunId("");
          setMediaId("");
          reset();
        }}
      />
      {inspectionId ? (
        <fieldset className={styles.tabs}>
          <legend>Detection</legend>
          <label>
            <input
              type="radio"
              name={group}
              checked={kind === "model"}
              onChange={() => {
                setKind("model");
                reset();
              }}
            />
            Found by a model run
          </label>
          <label>
            <input
              type="radio"
              name={group}
              checked={kind === "added"}
              onChange={() => {
                setKind("added");
                reset();
              }}
            />
            Added by a reviewer
          </label>
        </fieldset>
      ) : null}
      {inspectionId && kind === "model" ? (
        <Pickable query={runs}>
          {(rows) =>
            rows.length === 0 ? (
              <p className={styles.notice}>No model runs for this inspection yet.</p>
            ) : (
              <SelectField
                label="Model run"
                value={runId}
                onChange={(e) => {
                  setRunId(e.target.value);
                  reset();
                }}
              >
                <option value="">Choose a model run</option>
                {rows.map((r) => (
                  <option key={r.id} value={r.id}>
                    {dateTime(r.queued_at)} · {r.status.replaceAll("_", " ")}
                    {r.source === "mock" ? " · MOCK DATA" : ""}
                  </option>
                ))}
              </SelectField>
            )
          }
        </Pickable>
      ) : null}
      {inspectionId && kind === "model" && runId ? (
        <RunDetections
          runId={runId}
          photos={photos}
          category={category}
          value={value}
          onChange={onChange}
        />
      ) : null}
      {inspectionId && kind === "added" ? (
        <Pickable query={photosQuery}>
          {() =>
            photoRows.length === 0 ? (
              <p className={styles.notice}>No uploaded photographs in this inspection.</p>
            ) : (
              <SelectField
                label="Photograph"
                value={mediaId}
                onChange={(e) => {
                  setMediaId(e.target.value);
                  reset();
                }}
              >
                <option value="">Choose a photograph</option>
                {photoRows.map((m) => (
                  <option key={m.id} value={m.id}>
                    {photoName(m, m.id)}
                  </option>
                ))}
              </SelectField>
            )
          }
        </Pickable>
      ) : null}
      {inspectionId && kind === "added" && mediaId ? (
        <AddedDetections mediaId={mediaId} category={category} value={value} onChange={onChange} />
      ) : null}
    </div>
  );
}

/** An uploaded photograph of one of the survey's inspections. */
export function PhotoPicker({
  surveyId,
  value,
  onChange,
  exclude,
}: {
  surveyId: string;
  value: string | null;
  onChange: (mediaId: string | null) => void;
  /** Photographs already linked as plain evidence. */
  exclude: ReadonlySet<string>;
}) {
  const { orgId } = useOrg();
  const [inspectionId, setInspectionId] = useState("");
  const photos = useInspectionPhotos(orgId, inspectionId);
  const name = useId();
  return (
    <div className={styles.stack}>
      <InspectionSelect
        surveyId={surveyId}
        value={inspectionId}
        onChange={(id) => {
          setInspectionId(id);
          onChange(null);
        }}
      />
      {inspectionId ? (
        <Pickable query={photos}>
          {(rows) => {
            const usable = rows.filter((m) => isUsablePhoto(m) && !exclude.has(m.id));
            if (usable.length === 0) {
              return (
                <p className={styles.notice}>
                  No uploaded photographs in this inspection that are not already linked.
                </p>
              );
            }
            return (
              <ul className={styles.choices} aria-label="Photographs">
                {usable.map((m) => (
                  <li key={m.id}>
                    <label>
                      <input
                        type="radio"
                        name={name}
                        checked={value === m.id}
                        onChange={() => onChange(m.id)}
                      />
                      <Thumb media={m} />
                      <span className={styles.choiceText}>
                        <strong>{photoName(m, m.id)}</strong>
                        <span className={styles.meta}>Uploaded {dateTime(m.created_at)}</span>
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            );
          }}
        </Pickable>
      ) : null}
    </div>
  );
}
