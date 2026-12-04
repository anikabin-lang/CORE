import { Link, Navigate, useSearchParams, type RouteObject } from "react-router";

import { LoginPage } from "../features/auth/LoginPage";
import { useMe } from "../features/auth/queries";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { InspectionsPage } from "../features/inspections/InspectionsPage";
import { LoadDetailPage } from "../features/loads/LoadDetailPage";
import { LoadsPage } from "../features/loads/LoadsPage";
import { BuildingDetailPage } from "../features/projects/BuildingDetailPage";
import { ProjectDetailPage } from "../features/projects/ProjectDetailPage";
import { ProjectsPage } from "../features/projects/ProjectsPage";
import { SiteDetailPage } from "../features/sites/SiteDetailPage";
import { SitesPage } from "../features/sites/SitesPage";
import { SurveyDetailPage } from "../features/surveys/SurveyDetailPage";

import { NAV_GROUPS } from "./navigation";
import { OrgLayout } from "./OrgLayout";
import { RequireAuth } from "./RequireAuth";
import { RequireRole } from "./RequireRole";
import { NotFound, RouteError } from "./RouteError";
import { StatusScreen } from "./StatusScreen";

/** Sections ``/?to=`` may open: the workspace navigation's own entries, nothing else. */
const SECTIONS = new Set(NAV_GROUPS.flatMap((g) => g.items.map((i) => i.to)).filter(Boolean));

/**
 * ``/``: the first organisation of the signed-in user (validated again by OrgLayout).
 * ``/?to=<section>`` opens that section of it, so public pages can link into the workspace
 * without knowing an organisation; anything not in the navigation falls back to the dashboard.
 */
function OrgRedirect() {
  const me = useMe();
  const [search] = useSearchParams();
  const to = search.get("to") ?? "";
  const section = SECTIONS.has(to) ? `/${to}` : "";
  const first = me.data?.memberships[0];
  if (!first) {
    return (
      <StatusScreen
        code="Account"
        title="No organisations"
        actions={<Link to="/overview">The CORE story</Link>}
      >
        <p>
          Your account is not a member of any organisation yet. Ask an administrator for an
          invitation.
        </p>
      </StatusScreen>
    );
  }
  return <Navigate to={`/orgs/${first.organization_id}${section}`} replace />;
}

export const routes: RouteObject[] = [
  {
    // The cinematic Overview. Public and data-free; its heavy 3D code loads only here.
    path: "/overview",
    lazy: async () => ({
      Component: (await import("../features/overview/OverviewPage")).OverviewPage,
    }),
    errorElement: <RouteError />,
  },
  { path: "/login", element: <LoginPage />, errorElement: <RouteError /> },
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
      { index: true, element: <OrgRedirect /> },
      {
        path: "orgs/:orgId",
        element: <OrgLayout />,
        errorElement: <RouteError />,
        children: [
          { index: true, element: <DashboardPage /> },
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
