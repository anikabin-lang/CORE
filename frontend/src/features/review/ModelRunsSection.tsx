import { useState } from "react";

import type { Media, ModelRun } from "../../api/types";
import { Badge, StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { DataTable, type Column } from "../../components/DataTable";
import { SourceBadge } from "../../components/MockBadge";
import { useI18n } from "../../i18n/I18nProvider";
import { newIdempotencyKey } from "../media/uploader";
import { ActionError } from "../common/ui";

import { isActiveRun, useRunAction, useRunInputs, useStartRun } from "./queries";
import styles from "./review.module.css";

const INPUT_TONE: Record<string, "info" | "success" | "danger" | "muted"> = {
  pending: "info",
  succeeded: "success",
  failed: "danger",
  cancelled: "muted",
};

function ProgressSummary({ run }: { run: ModelRun }) {
  const { t, formatNumber } = useI18n();
  const { succeeded, failed, cancelled, total } = run.progress;
  const done = succeeded + failed + cancelled;
  if (total === 0) return <span>{t("review.preparingPhotos")}</span>;
  const active = isActiveRun(run);
  return (
    <div className={styles.progress}>
      <span>
        {t("review.analysedProgress", {
          done: formatNumber(done),
          total: formatNumber(total),
        })}
        {failed > 0 ? t("review.failedPart", { count: formatNumber(failed) }) : ""}
        {cancelled > 0 ? t("review.cancelledPart", { count: formatNumber(cancelled) }) : ""}
      </span>
      {active ? (
        <progress value={done} max={total} aria-label={t("review.analysisProgressAria")} />
      ) : null}
    </div>
  );
}

function RunActions({
  orgId,
  run,
  canRun,
  selected,
  onSelect,
  onStarted,
}: {
  orgId: string;
  run: ModelRun;
  canRun: boolean;
  selected: boolean;
  onSelect: (runId: string) => void;
  onStarted: (runId: string) => void;
}) {
  const { t } = useI18n();
  const actions = useRunAction(orgId, run.id);
  const [retryKey, setRetryKey] = useState(newIdempotencyKey);
  const retryable = run.progress.failed + run.progress.cancelled > 0;
  const active = isActiveRun(run);
  const busy = actions.cancel.isPending || actions.reconcile.isPending || actions.retry.isPending;

  return (
    <div className={styles.runActions}>
      {run.status === "succeeded" || run.status === "partially_succeeded" ? (
        <Button variant={selected ? "secondary" : "primary"} onClick={() => onSelect(run.id)}>
          {selected ? t("review.viewingResults") : t("review.viewAiResultsButton")}
        </Button>
      ) : null}
      {canRun && active ? (
        <Button variant="danger" busy={busy} onClick={() => actions.cancel.mutate()}>
          {t("review.cancelRun")}
        </Button>
      ) : null}
      {canRun && active ? (
        <Button variant="secondary" busy={busy} onClick={() => actions.reconcile.mutate()}>
          {t("review.reconcile")}
        </Button>
      ) : null}
      {canRun && !active && retryable ? (
        <Button
          variant="secondary"
          busy={busy}
          onClick={() =>
            actions.retry.mutate(retryKey, {
              onSuccess: (next) => {
                setRetryKey(newIdempotencyKey());
                onStarted(next.id);
              },
            })
          }
        >
          {t("review.retryFailedPhotos")}
        </Button>
      ) : null}
      <ActionError error={actions.cancel.error ?? actions.reconcile.error ?? actions.retry.error} />
    </div>
  );
}

function RunInputs({ orgId, runId, photos }: { orgId: string; runId: string; photos: Media[] }) {
  const { t, localizeStatus } = useI18n();
  const [open, setOpen] = useState(false);
  const inputs = useRunInputs(orgId, runId, open);
  const rows = inputs.data?.pages.flatMap((p) => p.items) ?? [];
  const nameById = new Map(
    photos.map((p) => [p.id, p.original_filename ?? t("media.photoFallback")]),
  );

  return (
    <details className={styles.inputs} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{t("review.perPhotoDetails")}</summary>
      {inputs.isPending ? <p className={styles.small}>{t("review.loadingPhotoStatus")}</p> : null}
      {inputs.isError ? <ActionError error={inputs.error} /> : null}
      {rows.length > 0 ? (
        <DataTable
          caption={t("review.photosAnalysedCaption")}
          rows={rows}
          rowKey={(i) => i.id}
          columns={[
            {
              header: t("review.colPhoto"),
              cell: (i) => nameById.get(i.media_asset_id) ?? t("review.inspectionPhotoFallback"),
            },
            {
              header: t("review.colStatus"),
              cell: (i) => (
                <Badge tone={INPUT_TONE[i.status] ?? "neutral"}>{localizeStatus(i.status)}</Badge>
              ),
            },
            { header: t("review.colDetections"), cell: (i) => i.prediction_count },
            {
              header: t("review.colDimensions"),
              cell: (i) => `${i.rendition.width}×${i.rendition.height}`,
            },
            { header: t("review.colError"), cell: (i) => i.error_code ?? t("common.noneDash") },
          ]}
        />
      ) : null}
    </details>
  );
}

/**
 * Primary AI analysis trigger, honest progress indicator, and expandable technical
 * run history. Technical tables stay tucked away so the segmented photograph workbench
 * remains the centre of the experience.
 */
export function ModelRunsSection({
  orgId,
  inspectionId,
  inspectionContext = "incoming_load",
  inspectionStatus,
  runs,
  photos,
  processingVideosCount = 0,
  selectedRunId,
  hasOpenPhoto,
  onOpenResults,
  onStarted,
  showHistoryDrawer = true,
}: {
  orgId: string;
  inspectionId: string;
  inspectionContext?: string;
  inspectionStatus: string;
  runs: ModelRun[];
  photos: Media[];
  processingVideosCount?: number;
  selectedRunId: string | null;
  hasOpenPhoto: boolean;
  onOpenResults: (runId: string) => void;
  onStarted: (runId: string) => void;
  showHistoryDrawer?: boolean;
}) {
  const { t, formatNumber, localizeStatus } = useI18n();
  const start = useStartRun(orgId, inspectionId);
  const [startKey, setStartKey] = useState(newIdempotencyKey);
  const selectedRun = runs.find((r) => r.id === selectedRunId) ?? runs[0] ?? null;
  const open = inspectionStatus === "open";
  const aiEnabledForWorkflow = inspectionContext !== "pre_demolition";
  const readyCount = photos.length;
  const videoFramesCount = photos.filter((p) => p.parent_media_id).length;

  const startAnalysis = () =>
    start.mutate(startKey, {
      onSuccess: (run) => {
        setStartKey(newIdempotencyKey());
        onStarted(run.id);
      },
    });

  const latestViewable = runs.find(
    (r) => r.status === "succeeded" || r.status === "partially_succeeded",
  );
  const activeRun = runs.find((r) => isActiveRun(r));

  const framesPart =
    videoFramesCount === 0
      ? ""
      : videoFramesCount === 1
        ? t("review.readyFramesPartSingle")
        : t("review.readyFramesPart", { frames: formatNumber(videoFramesCount) });

  return (
    <section className={styles.analysisPanel} aria-label={t("review.aiSectionAria")}>
      <div className={styles.analysisBar}>
        <div>
          <h2 className={styles.analysisHeading}>{t("review.aiHeading")}</h2>
          {!aiEnabledForWorkflow ? (
            <p className={styles.small}>{t("review.beforeAiDeferredNote")}</p>
          ) : open ? (
            <p className={styles.small}>
              {processingVideosCount > 0
                ? processingVideosCount === 1
                  ? t("review.extractingFramesSingle")
                  : t("review.extractingFramesBanner", {
                      count: formatNumber(processingVideosCount),
                    })
                : readyCount > 0
                  ? readyCount === 1
                    ? t("review.readySummarySingle", { framesPart })
                    : t("review.readySummary", {
                        count: formatNumber(readyCount),
                        framesPart,
                      })
                  : t("review.uploadPrompt")}
            </p>
          ) : (
            <p className={styles.small}>
              {t("review.closedInspectionNoRuns", { status: localizeStatus(inspectionStatus) })}
            </p>
          )}
        </div>

        <div className={styles.buttons}>
          {open && aiEnabledForWorkflow ? (
            <Button
              busy={start.isPending}
              disabled={readyCount === 0 || Boolean(activeRun)}
              onClick={startAnalysis}
            >
              {activeRun ? t("review.runningAiButton") : t("review.startAiButton")}
            </Button>
          ) : null}
          {latestViewable && !hasOpenPhoto ? (
            <Button variant="secondary" onClick={() => onOpenResults(latestViewable.id)}>
              {t("review.viewAiResultsButton")}
            </Button>
          ) : null}
        </div>
      </div>

      <ActionError error={start.error} />

      {selectedRun && isActiveRun(selectedRun) ? (
        <div className={styles.activeBanner} role="status" aria-live="polite">
          <div className={styles.activeBannerHeader}>
            <StatusBadge status={selectedRun.status} />
            <strong>{t("review.analysingHeading")}</strong>
            {selectedRun.source === "mock" ? <SourceBadge source="mock" /> : null}
          </div>
          <ProgressSummary run={selectedRun} />
          <p className={styles.small}>{t("review.autoOpenNote")}</p>
        </div>
      ) : null}

      {selectedRun && selectedRun.status === "partially_succeeded" ? (
        <div className={styles.partialAlert} role="status">
          <strong>
            {selectedRun.progress.succeeded === 1
              ? t("review.partialSucceededSingle", {
                  failed: formatNumber(selectedRun.progress.failed),
                })
              : t("review.partialSucceededTitle", {
                  succeeded: formatNumber(selectedRun.progress.succeeded),
                  failed: formatNumber(selectedRun.progress.failed),
                })}
          </strong>{" "}
          {t("review.partialSucceededBody")}
        </div>
      ) : null}

      {selectedRun && selectedRun.status === "failed" ? (
        <div className={styles.partialAlert} role="alert">
          {selectedRun.error
            ? t("review.failedRunAlert", { code: selectedRun.error.code })
            : t("review.failedRunGeneric")}
        </div>
      ) : null}

      {showHistoryDrawer && runs.length > 0 ? (
        <TechnicalRunHistory
          orgId={orgId}
          inspectionStatus={inspectionStatus}
          runs={runs}
          photos={photos}
          selectedRunId={selectedRunId}
          onOpenResults={onOpenResults}
          onStarted={onStarted}
        />
      ) : null}
    </section>
  );
}

export function TechnicalRunHistory({
  orgId,
  inspectionStatus,
  runs,
  photos,
  selectedRunId,
  onOpenResults,
  onStarted,
}: {
  orgId: string;
  inspectionStatus: string;
  runs: ModelRun[];
  photos: Media[];
  selectedRunId: string | null;
  onOpenResults: (runId: string) => void;
  onStarted: (runId: string) => void;
}) {
  const { t, formatDateTime, formatNumber, localizeStatus } = useI18n();
  if (runs.length === 0) return null;
  const open = inspectionStatus === "open";
  const selectedRun = runs.find((r) => r.id === selectedRunId) ?? runs[0] ?? null;

  const columns: Column<ModelRun>[] = [
    {
      header: t("review.colModel"),
      cell: (r) => (
        <div className={styles.stack}>
          <span>{r.model.name}</span>
          <span className={styles.mono}>{r.model.version}</span>
          {r.source === "mock" ? (
            <SourceBadge source="mock" />
          ) : (
            <Badge tone="success">{localizeStatus("live")}</Badge>
          )}
        </div>
      ),
    },
    {
      header: t("review.colStatus"),
      cell: (r) => (
        <div className={styles.stack}>
          <StatusBadge status={r.status} />
          {r.error ? <span className={styles.mono}>{r.error.code}</span> : null}
        </div>
      ),
    },
    { header: t("review.colProgress"), cell: (r) => <ProgressSummary run={r} /> },
    { header: t("review.colStarted"), cell: (r) => formatDateTime(r.queued_at) },
    {
      header: t("review.colActions"),
      cell: (r) => (
        <RunActions
          orgId={orgId}
          run={r}
          canRun={open}
          selected={r.id === selectedRunId}
          onSelect={onOpenResults}
          onStarted={onStarted}
        />
      ),
    },
  ];

  return (
    <details className={styles.techDetails}>
      <summary>{t("review.technicalHistorySummary", { count: formatNumber(runs.length) })}</summary>
      <div className={styles.techBody}>
        <DataTable
          caption={t("review.modelRunsCaption")}
          rows={runs}
          rowKey={(r) => r.id}
          columns={columns}
        />
        {selectedRun ? <RunInputs orgId={orgId} runId={selectedRun.id} photos={photos} /> : null}
      </div>
    </details>
  );
}
