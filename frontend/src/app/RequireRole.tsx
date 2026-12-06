import { Outlet } from "react-router";

import type { Role } from "../api/types";
import { EmptyState } from "../components/States";
import { useOrg } from "../features/organizations/OrgContext";
import { useI18n } from "../i18n/I18nProvider";

/** Hides a page from roles that cannot use it. The backend still checks every request. */
export function RequireRole({ roles }: { roles: readonly Role[] }) {
  const { membership } = useOrg();
  const { t } = useI18n();
  if (!roles.includes(membership.role)) {
    return <EmptyState title={t("nav.notAvailableTitle")}>{t("nav.notAvailableBody")}</EmptyState>;
  }
  return <Outlet />;
}
