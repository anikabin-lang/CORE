import { lazy, Suspense } from "react";
import { Link, Navigate, useSearchParams, type RouteObject } from "react-router";

import { ErrorState, LoadingState } from "../components/States";
import { LoginPage } from "../features/auth/LoginPage";
import { LogoutPage } from "../features/auth/LogoutPage";
import { RegisterPage } from "../features/auth/RegisterPage";
import { useAuthOptions, useMe } from "../features/auth/queries";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { InspectionsPage } from "../features/inspections/InspectionsPage";
import { LoadDetailPage } from "../features/loads/LoadDetailPage";
import { LoadsPage } from "../features/loads/LoadsPage";
import { BuildingDetailPage } from "../features/projects/BuildingDetailPage";
import { ProjectDetailPage } from "../features/projects/ProjectDetailPage";
import { ProjectsPage } from "../features/projects/ProjectsPage";
import { SiteDetailPage } from "../features/sites/SiteDetailPage";
import { SitesPage } from "../features/sites/SitesPage";
import { StartInspectionPage } from "../features/start/StartInspectionPage";
import { SurveyDetailPage } from "../features/surveys/SurveyDetailPage";
import { useI18n } from "../i18n/I18nProvider";

import { NAV_GROUPS } from "./navigation";
import { OrgLayout } from "./OrgLayout";
import { RequireAuth } from "./RequireAuth";
import { RequireRole } from "./RequireRole";
import { NotFound, RouteError } from "./RouteError";
import { StatusScreen } from "./StatusScreen";

/** Sections ``/?to=`` may open: the workspace navigation's own entries, nothing else. */
const SECTIONS = new Set(NAV_GROUPS.flatMap((g) => g.items.map((i) => i.to)).filter(Boolean));
const LazyOverviewPage = lazy(async () => ({
  default: (await import("../features/overview/OverviewPage")).OverviewPage,
}));

/**
 * ``/`` and ``/dashboard``: the first organisation of the signed-in user (validated again by OrgLayout).
 * ``/?to=<section>`` opens that section of it, so public pages can link into the workspace
 * without knowing an organisation; anything not in the navigation falls back to the dashboard.
 */
function OrgRedirect() {
  const { t } = useI18n();
  const me = useMe();
  const [search] = useSearchParams();
  const to = search.get("to") ?? "";
  const section = SECTIONS.has(to) ? `/${to}` : "";
  const first = me.data?.memberships[0];
  if (!first) {
    return (
      <StatusScreen
        code={t("nav.noOrgCode")}
        title={t("nav.noOrgTitle")}
        actions={<Link to="/overview">{t("common.coreStory")}</Link>}
      >
        <p>{t("nav.noOrgBody")}</p>
      </StatusScreen>
    );
  }
  return <Navigate to={`/orgs/${first.organization_id}${section}`} replace />;
}

function OverviewRoute() {
  const { t } = useI18n();
  const me = useMe();
  const options = useAuthOptions();
  return (
    <Suspense fallback={<LoadingState label={t("auth.loadingCore")} />}>
      <LazyOverviewPage
        signedIn={Boolean(me.data)}
        registrationEnabled={options.data?.public_registration_enabled ?? false}
      />
    </Suspense>
  );
}

/**
 * ``/``: authenticated visitors continue to their organisation dashboard; unauthenticated
 * visitors see the public CORE overview with Create Account and Sign In actions (D-047).
 */
function HomePage() {
  const { t } = useI18n();
  const me = useMe();
  const options = useAuthOptions();
  if (me.isPending) {
    return (
      <main aria-busy="true">
        <LoadingState label={t("auth.checkingSession")} />
      </main>
    );
  }
  if (me.isError) return <ErrorState error={me.error} onRetry={() => void me.refetch()} />;
  if (me.data) return <OrgRedirect />;
  return (
    <Suspense fallback={<LoadingState label={t("auth.loadingCore")} />}>
      <LazyOverviewPage
        signedIn={false}
        registrationEnabled={options.data?.public_registration_enabled ?? false}
      />
    </Suspense>
  );
}

export const routes: RouteObject[] = [
  { index: true, element: <HomePage />, errorElement: <RouteError /> },
  {
    // The cinematic Overview. Public and data-free; its heavy 3D code loads only here and at /.
    path: "/overview",
    element: <OverviewRoute />,
    errorElement: <RouteError />,
  },
  { path: "/register", element: <RegisterPage />, errorElement: <RouteError /> },
  { path: "/login", element: <LoginPage />, errorElement: <RouteError /> },
  { path: "/logout", element: <LogoutPage />, errorElement: <RouteError /> },
  // Public: the link in the invitation email (token in the URL fragment).
  {
    path: "/invitations/accept",
    lazy: async () => ({
      Component: (await import("../features/auth/AcceptInvitationPage")).AcceptInvitationPage,
    }),
    errorElement: <RouteError />,
  },
  {
    element: <RequireAuth />,
    errorElement: <RouteError />,
    children: [
      { path: "dashboard", element: <OrgRedirect /> },
      {
        path: "orgs/:orgId",
        element: <OrgLayout />,
        errorElement: <RouteError />,
        children: [
          { index: true, element: <DashboardPage /> },
          { path: "start", element: <StartInspectionPage /> },
          { path: "sites", element: <SitesPage /> },
          { path: "sites/:siteId", element: <SiteDetailPage /> },
          { path: "projects", element: <ProjectsPage /> },
          { path: "projects/:projectId", element: <ProjectDetailPage /> },
          { path: "buildings/:buildingId", element: <BuildingDetailPage /> },
          { path: "surveys/:surveyId", element: <SurveyDetailPage /> },
          { path: "loads", element: <LoadsPage /> },
          { path: "loads/:loadId", element: <LoadDetailPage /> },
          { path: "inspections", element: <InspectionsPage /> },
          {
            path: "inspections/:inspectionId",
            lazy: async () => ({
              Component: (await import("../features/inspections/InspectionDetailPage"))
                .InspectionDetailPage,
            }),
          },
          {
            path: "inventory",
            lazy: async () => ({
              Component: (await import("../features/inventory/InventoryPage")).InventoryPage,
            }),
          },
          {
            path: "inventory-items/:itemId",
            lazy: async () => ({
              Component: (await import("../features/inventory/InventoryItemPage"))
                .InventoryItemPage,
            }),
          },
          {
            element: <RequireRole roles={["org_admin"]} />,
            children: [
              {
                path: "members",
                lazy: async () => ({
                  Component: (await import("../features/members/MembersPage")).MembersPage,
                }),
              },
            ],
          },
        ],
      },
    ],
  },
  { path: "*", element: <NotFound />, errorElement: <RouteError /> },
];
