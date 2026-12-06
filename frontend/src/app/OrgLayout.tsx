import { Suspense, useEffect } from "react";
import { Link, Outlet, useParams } from "react-router";

import { isApiError } from "../api/problem";
import { ErrorState, LoadingState } from "../components/States";
import { useMe } from "../features/auth/queries";
import { OrgContext } from "../features/organizations/OrgContext";
import { useOrganization } from "../features/organizations/queries";
import { useI18n } from "../i18n/I18nProvider";

import { Shell } from "./Shell";
import { StatusScreen } from "./StatusScreen";

function NoAccess() {
  const { t } = useI18n();
  return (
    <StatusScreen
      code={t("nav.noAccessCode")}
      title={t("nav.noAccessTitle")}
      actions={<Link to="/">{t("nav.noOrgTitle")}</Link>}
    >
      <p>{t("nav.noAccessBody")}</p>
    </StatusScreen>
  );
}

/**
 * The organisation in the URL is only a request. It is used when it is one of the
 * signed-in user's memberships *and* the server agrees (``GET /orgs/{id}``); no
 * organisation data is asked for before that.
 */
export function OrgLayout() {
  const { orgId = "" } = useParams();
  const { t } = useI18n();
  const me = useMe();
  const membership = me.data?.memberships.find((m) => m.organization_id === orgId);
  const organization = useOrganization(membership ? orgId : null);

  useEffect(() => {
    // Warm DashboardPage chunk in parallel with /me and /orgs/:id lookup to eliminate serial fetch waterfall.
    void import("../features/dashboard/DashboardPage");
  }, []);

  if (!me.data) return <LoadingState />;
  if (!membership) return <NoAccess />;
  if (organization.isPending) return <LoadingState label={t("nav.loadingOrg")} />;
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
        <Suspense fallback={<LoadingState />}>
          <Outlet key={orgId} />
        </Suspense>
      </Shell>
    </OrgContext>
  );
}
