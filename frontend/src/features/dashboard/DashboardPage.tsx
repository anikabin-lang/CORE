import { Badge } from "../../components/Badge";
import { DataTable } from "../../components/DataTable";
import { SourceBadge } from "../../components/MockBadge";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import { useOrg } from "../organizations/OrgContext";

import { useRecentModelRuns } from "./queries";

const when = (iso: string) => new Date(iso).toLocaleString("en-GB");

export function DashboardPage() {
  const { orgId, organization, membership } = useOrg();
  const runs = useRecentModelRuns(orgId);

  return (
    <>
      <h1>{organization.name}</h1>
      <p>
        Signed in as <strong>{membership.role.replace("_", " ")}</strong>.
      </p>
      <h2>Recent model runs</h2>
      {runs.isPending ? <LoadingState /> : null}
      {runs.isError ? <ErrorState error={runs.error} onRetry={() => void runs.refetch()} /> : null}
      {runs.data && runs.data.items.length === 0 ? (
        <EmptyState title="No model runs yet">
          Runs started on an inspection appear here.
        </EmptyState>
      ) : null}
      {runs.data && runs.data.items.length > 0 ? (
        <DataTable
          caption="Recent model runs"
          rows={runs.data.items}
          rowKey={(run) => run.id}
          columns={[
            { header: "Context", cell: (run) => run.context.replaceAll("_", " ") },
            { header: "Status", cell: (run) => <Badge>{run.status.replaceAll("_", " ")}</Badge> },
            { header: "Queued", cell: (run) => when(run.queued_at) },
            { header: "Source", cell: (run) => <SourceBadge source={run.source} /> },
          ]}
        />
      ) : null}
    </>
  );
}
