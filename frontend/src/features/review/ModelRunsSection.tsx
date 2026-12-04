import type { InfiniteData, UseInfiniteQueryResult } from "@tanstack/react-query";
import { useState } from "react";

import type { Inspection, Media, ModelRun } from "../../api/types";
import { Badge, StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { DataTable } from "../../components/DataTable";
import { SourceBadge } from "../../components/MockBadge";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import { dateTime } from "../common/format";
import { ActionError, Section } from "../common/ui";
import { newIdempotencyKey } from "../media/uploader";
import { useOrg } from "../organizations/OrgContext";

import { isActiveRun, useRunAction, useRunInputs, useStartRun } from "./queries";
import styles from "./review.module.css";

type RunsQuery = UseInfiniteQueryResult<
  InfiniteData<{ items: ModelRun[]; next_cursor: string | null }>
>;

const FINISHED_WITH_GAPS = new Set(["failed", "partially_succeeded", "cancelled"]);

function Progress({ run }: { run: ModelRun }) {
  const { succeeded, failed, cancelled, pending, total } = run.progress;
  const done = succeeded + failed + cancelled;
  return (
    <div className={styles.progress}>
      <span>
        {succeeded} of {total} succeeded
        {failed > 0 ? ` · ${failed} failed` : ""}
        {cancelled > 0 ? ` · ${cancelled} cancelled` : ""}
        {pending > 0 ? ` · ${pending} pending` : ""}
      </span>
      {isActiveRun(run) ? (
        <progress max={Math.max(total, 1)} value={done} aria-label="Photographs processed" />
      ) : null}
    </div>
  );
}

/** Cancel, retry and reconcile, offered only when the backend would accept them. */
function RunActions({
  run,
  inspectionOpen,
  canWrite,
  selected,
  onSelect,
}: {
  run: ModelRun;
  inspectionOpen: boolean;
  canWrite: boolean;
  selected: boolean;
  onSelect: (runId: string) => void;
}) {
  const { orgId } = useOrg();
  const actions = useRunAction(orgId, run.id);
  const active = isActiveRun(run);
  const retriable =
    inspectionOpen &&
    FINISHED_WITH_GAPS.has(run.status) &&
    run.progress.failed + run.progress.cancelled > 0;
  const error = actions.cancel.error ?? actions.retry.error ?? actions.reconcile.error;
  return (
    <div className={styles.runActions}>
      <Button variant="secondary" aria-pressed={selected} onClick={() => onSelect(run.id)}>
        {selected ? "Showing results" : "Show results"}
      </Button>
      {canWrite && active && run.cancel_requested_at === null ? (
        <Button
          variant="danger"
          busy={actions.cancel.isPending}
          onClick={() => actions.cancel.mutate()}
        >
          Cancel run
        </Button>
      ) : null}
      {canWrite && active ? (
        <Button
          variant="secondary"
          busy={actions.reconcile.isPending}
          onClick={() => actions.reconcile.mutate()}
          title="Repair a run that looks stuck because its job ended without reporting back"
        >
          Reconcile
        </Button>
      ) : null}
      {canWrite && retriable ? (
        <Button
          variant="secondary"
          busy={actions.retry.isPending}
          onClick={() =>
            actions.retry.mutate(newIdempotencyKey(), { onSuccess: (r) => onSelect(r.id) })
          }
        >
          Retry failed photographs
        </Button>
      ) : null}
      <ActionError error={error} />
    </div>
  );
}

/** What happened to each photograph of the selected run. */
function RunInputs({ run, photos }: { run: ModelRun; photos: Media[] }) {
  const { orgId } = useOrg();
  const inputs = useRunInputs(orgId, run.id, true);
  const nameOf = (id: string) => photos.find((m) => m.id === id)?.original_filename ?? "Photograph";
  if (inputs.isPending) return <LoadingState />;
  if (inputs.isError) return <ErrorState error={inputs.error} />;
  const rows = inputs.data.pages.flatMap((p) => p.items);
  return (
    <DataTable
      caption="Photographs in the selected run"
      rowKey={(i) => i.id}
      rows={rows}
      columns={[
        { header: "Photograph", cell: (i) => nameOf(i.media_asset_id) },
        { header: "Outcome", cell: (i) => <StatusBadge status={i.status} /> },
        { header: "Predictions", cell: (i) => i.prediction_count },
        {
          header: "Error",
          cell: (i) =>
            i.error_code ? `${i.error_code}${i.error_retryable ? " (can be retried)" : ""}` : "—",
        },
        {
          header: "Rendition sent",
          cell: (i) => (
            <span className={styles.mono}>
              {i.rendition.width}×{i.rendition.height} · {i.rendition.preprocessing_version}
            </span>
          ),
        },
      ]}
    />
  );
}

function InputsDetails({ run, photos }: { run: ModelRun; photos: Media[] }) {
  const [open, setOpen] = useState(false);
  return (
    <details className={styles.inputs} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Photographs in the selected run</summary>
      {open ? <RunInputs run={run} photos={photos} /> : null}
    </details>
  );
}

export function ModelRunsSection({
  inspection,
  runs,
  selectedRun,
  onSelect,
  canWrite,
  photos,
}: {
  inspection: Inspection;
  runs: RunsQuery;
  selectedRun: ModelRun | null;
  onSelect: (runId: string) => void;
  canWrite: boolean;
  photos: Media[];
}) {
  const { orgId } = useOrg();
  const start = useStartRun(orgId, inspection.id);
  const open = inspection.status === "open";
  const rows = runs.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <Section
      title="Model runs"
      note="A run sends every processed photograph of this inspection to the inference service. Its results are predictions; nothing is final until a reviewer checks it."
      actions={
        canWrite && open ? (
          <Button
            busy={start.isPending}
            onClick={() => start.mutate(newIdempotencyKey(), { onSuccess: (r) => onSelect(r.id) })}
          >
            Start model run
          </Button>
        ) : null
      }
    >
      {canWrite && !open ? (
        <p className={styles.hint}>A {inspection.status} inspection accepts no new model runs.</p>
      ) : null}
      <ActionError error={start.error} />
      {runs.isPending ? <LoadingState /> : null}
      {runs.isError ? <ErrorState error={runs.error} onRetry={() => void runs.refetch()} /> : null}
      {runs.isSuccess && rows.length === 0 ? (
        <EmptyState title="No model runs yet">
          {canWrite && open
            ? "Start a run once the photographs have finished processing."
            : "Nobody has run the model on this inspection."}
        </EmptyState>
      ) : null}
      {rows.length > 0 ? (
        <DataTable
          caption="Model runs"
          rowKey={(r) => r.id}
          rows={rows}
          columns={[
            {
              header: "Queued",
              cell: (r) => (
                <span className={styles.stack}>
                  <span>{dateTime(r.queued_at)}</span>
                  {r.retry_of_model_run_id ? <Badge tone="muted">Retry</Badge> : null}
                </span>
              ),
            },
            {
              header: "Status",
              cell: (r) => (
                <span className={styles.stack}>
                  <StatusBadge status={r.status} />
                  {r.cancel_requested_at && isActiveRun(r) ? (
                    <span className={styles.small}>Cancellation requested</span>
                  ) : null}
                  {r.error ? <span className={styles.small}>Error: {r.error.code}</span> : null}
                </span>
              ),
            },
            { header: "Progress", cell: (r) => <Progress run={r} /> },
            {
              header: "Source",
              cell: (r) => (
                <span className={styles.stack}>
                  <SourceBadge source={r.source} />
                  {r.source === "live" ? <Badge tone="warning">Research baseline</Badge> : null}
                  <span className={styles.mono}>
                    {r.model.name} {r.model.version}
                  </span>
                </span>
              ),
            },
            {
              header: "Actions",
              cell: (r) => (
                <RunActions
                  run={r}
                  inspectionOpen={open}
                  canWrite={canWrite}
                  selected={selectedRun?.id === r.id}
                  onSelect={onSelect}
                />
              ),
            },
          ]}
        />
      ) : null}
      {runs.hasNextPage ? (
        <Button
          variant="secondary"
          busy={runs.isFetchingNextPage}
          onClick={() => void runs.fetchNextPage()}
        >
          Load more runs
        </Button>
      ) : null}
      {selectedRun ? (
        <InputsDetails key={selectedRun.id} run={selectedRun} photos={photos} />
      ) : null}
    </Section>
  );
}
