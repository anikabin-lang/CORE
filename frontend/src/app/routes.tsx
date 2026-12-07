import { lazy, Suspense } from "react";
import { Link, Navigate, useSearchParams, type RouteObject } from "react-router";

import { ErrorState, LoadingState } from "../components/States";
import { useAuthOptions, useMe } from "../features/auth/queries";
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
        actions={
          <>
            <Link to="/logout">{t("nav.signOut")}</Link>
            <Link to="/overview">{t("common.coreStory")}</Link>
          </>
        }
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

const pages: RouteObject[] = [
  { index: true, element: <HomePage />, errorElement: <RouteError /> },
  {
    // The cinematic Overview. Public and data-free; its heavy 3D code loads only here and at /.
    path: "/overview",
    element: <OverviewRoute />,
    errorElement: <RouteError />,
  },
  {
    path: "/register",
    lazy: async () => ({
      Component: (await import("../features/auth/RegisterPage")).RegisterPage,
    }),
    errorElement: <RouteError />,
  },
  {
    path: "/login",
    lazy: async () => ({
      Component: (await import("../features/auth/LoginPage")).LoginPage,
    }),
    errorElement: <RouteError />,
  },
  {
    path: "/logout",
    lazy: async () => ({
      Component: (await import("../features/auth/LogoutPage")).LogoutPage,
    }),
    errorElement: <RouteError />,
  },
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
          {
            index: true,
            lazy: async () => ({
              Component: (await import("../features/dashboard/DashboardPage")).DashboardPage,
            }),
          },
          {
            path: "start",
            lazy: async () => ({
              Component: (await import("../features/start/StartInspectionPage"))
                .StartInspectionPage,
            }),
          },
          {
            path: "sites",
            lazy: async () => ({
              Component: (await import("../features/sites/SitesPage")).SitesPage,
            }),
          },
          {
            path: "sites/:siteId",
            lazy: async () => ({
              Component: (await import("../features/sites/SiteDetailPage")).SiteDetailPage,
            }),
          },
          {
            path: "projects",
            lazy: async () => ({
              Component: (await import("../features/projects/ProjectsPage")).ProjectsPage,
            }),
          },
          {
            path: "projects/:projectId",
            lazy: async () => ({
              Component: (await import("../features/projects/ProjectDetailPage")).ProjectDetailPage,
            }),
          },
          {
            path: "buildings/:buildingId",
            lazy: async () => ({
              Component: (await import("../features/projects/BuildingDetailPage"))
                .BuildingDetailPage,
            }),
          },
          {
            path: "surveys/:surveyId",
            lazy: async () => ({
              Component: (await import("../features/surveys/SurveyDetailPage")).SurveyDetailPage,
            }),
          },
          {
            path: "loads",
            lazy: async () => ({
              Component: (await import("../features/loads/LoadsPage")).LoadsPage,
            }),
          },
          {
            path: "loads/:loadId",
            lazy: async () => ({
              Component: (await import("../features/loads/LoadDetailPage")).LoadDetailPage,
            }),
          },
          {
            path: "inspections",
            lazy: async () => ({
              Component: (await import("../features/inspections/InspectionsPage")).InspectionsPage,
            }),
          },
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

/**
 * Shown while the first page's code loads: the same placeholder as index.html, so the
 * first paint does not change (and React Router has a fallback for the initial render).
 */
const BOOT = (
  <div className="boot" aria-hidden="true">
    CORE
  </div>
);

export const routes: RouteObject[] = pages.map((route) => ({
  hydrateFallbackElement: BOOT,
  ...route,
}));
