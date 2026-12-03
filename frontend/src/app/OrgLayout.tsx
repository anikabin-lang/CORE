import { Link, Outlet, useParams } from "react-router";

import { isApiError } from "../api/problem";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { useMe } from "../features/auth/queries";
import { OrgContext } from "../features/organizations/OrgContext";
import { useOrganization } from "../features/organizations/queries";

import { Shell } from "./Shell";

function NoAccess() {
  return (
    <main style={{ padding: "2rem", maxWidth: "40rem", margin: "0 auto" }}>
      <EmptyState title="No access to this organisation">
        You are not a member of this organisation, or it does not exist.
      </EmptyState>
      <p style={{ textAlign: "center" }}>
        <Link to="/">Choose another organisation</Link>
      </p>
    </main>
  );
}

/**
 * The organisation in the URL is only a request. It is used when it is one of the
 * signed-in user's memberships *and* the server agrees (``GET /orgs/{id}``); no
 * organisation data is asked for before that.
 */
export function OrgLayout() {
  const { orgId = "" } = useParams();
  const me = useMe();
  const membership = me.data?.memberships.find((m) => m.organization_id === orgId);
  const organization = useOrganization(membership ? orgId : null);

  if (!me.data) return <LoadingState />;
  if (!membership) return <NoAccess />;
  if (organization.isPending) return <LoadingState label="Loading organisation…" />;
  if (organization.isError) {
    if (isApiError(organization.error) && [403, 404].includes(organization.error.status)) {
      return <NoAccess />;
    }
    return <ErrorState error={organization.error} onRetry={() => void organization.refetch()} />;
  }
  return (
    <OrgContext value={{ orgId, membership, organization: organization.data, me: me.data }}>
      <Shell>
        {/* keyed: a switch remounts the page, dropping forms and aborting uploads of the old organisation */}
        <Outlet key={orgId} />
      </Shell>
    </OrgContext>
  );
}
