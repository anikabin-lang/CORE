import { Navigate, type RouteObject } from "react-router";

import { EmptyState } from "../components/States";
import { LoginPage } from "../features/auth/LoginPage";
import { useMe } from "../features/auth/queries";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { PlaceholderPage } from "../features/placeholders/PlaceholderPage";

import { OrgLayout } from "./OrgLayout";
import { RequireAuth } from "./RequireAuth";
import { RequireRole } from "./RequireRole";
import { NotFound, RouteError } from "./RouteError";

/** ``/``: the first organisation of the signed-in user (validated again by OrgLayout). */
function OrgRedirect() {
  const me = useMe();
  const first = me.data?.memberships[0];
  if (!first) {
    return (
      <main style={{ padding: "2rem", maxWidth: "40rem", margin: "0 auto" }}>
        <EmptyState title="No organisations">
          Your account is not a member of any organisation yet. Ask an administrator for an
          invitation.
        </EmptyState>
      </main>
    );
  }
  return <Navigate to={`/orgs/${first.organization_id}`} replace />;
}

const placeholder = (path: string, title: string): RouteObject => ({
  path,
  element: <PlaceholderPage title={title} />,
});

export const routes: RouteObject[] = [
  { path: "/login", element: <LoginPage />, errorElement: <RouteError /> },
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
          placeholder("projects", "Projects and buildings"),
          placeholder("surveys", "Surveys"),
          placeholder("loads", "Incoming loads"),
          placeholder("inspections", "Inspections"),
          placeholder("media", "Media"),
          placeholder("inventory", "Inventory"),
          {
            element: <RequireRole roles={["org_admin"]} />,
            children: [placeholder("members", "Members")],
          },
        ],
      },
    ],
  },
  { path: "*", element: <NotFound />, errorElement: <RouteError /> },
];
