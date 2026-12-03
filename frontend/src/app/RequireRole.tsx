import { Outlet } from "react-router";

import type { Role } from "../api/types";
import { EmptyState } from "../components/States";
import { useOrg } from "../features/organizations/OrgContext";

/** Hides a page from roles that cannot use it. The backend still checks every request. */
export function RequireRole({ roles }: { roles: readonly Role[] }) {
  const { membership } = useOrg();
  if (!roles.includes(membership.role)) {
    return <EmptyState title="Not available">Your role cannot open this page.</EmptyState>;
  }
  return <Outlet />;
}
