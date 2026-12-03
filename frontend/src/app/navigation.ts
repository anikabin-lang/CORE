import type { Role } from "../api/types";

export interface NavItem {
  to: string; // relative to /orgs/:orgId
  label: string;
  /** Roles that see the item. A hint only: the backend decides what a role may do. */
  roles?: readonly Role[];
}

export const NAV_ITEMS: readonly NavItem[] = [
  { to: "", label: "Dashboard" },
  { to: "projects", label: "Projects and buildings" },
  { to: "surveys", label: "Surveys" },
  { to: "loads", label: "Incoming loads" },
  { to: "inspections", label: "Inspections" },
  { to: "media", label: "Media" },
  { to: "inventory", label: "Inventory" },
  { to: "members", label: "Members", roles: ["org_admin"] },
];

export function visibleNav(role: Role): NavItem[] {
  return NAV_ITEMS.filter((item) => !item.roles || item.roles.includes(role));
}
