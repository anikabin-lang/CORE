import type { Role } from "../api/types";
import { can, type Permission } from "../lib/permissions";

export interface NavItem {
  to: string; // relative to /orgs/:orgId
  label: string;
  /** One line under the label: what the area is for. */
  hint: string;
  /** Other sections that belong to this item (detail pages living under another path). */
  also?: readonly string[];
  /** Shown only to roles with this permission. A hint only: the backend decides. */
  needs?: Permission;
}

export interface NavGroup {
  label: string;
  items: readonly NavItem[];
}

/** The workspace, grouped the way work flows: records, then the two workflows, then results. */
export const NAV_GROUPS: readonly NavGroup[] = [
  {
    label: "Workspace",
    items: [{ to: "", label: "Dashboard", hint: "What needs attention" }],
  },
  {
    label: "Records",
    items: [
      { to: "sites", label: "Sites", hint: "Demolition sites and facilities" },
      {
        to: "projects",

        label: "Projects",
        hint: "Projects, buildings, surveys",
        also: ["buildings", "surveys"],
      },
    ],
  },
  {
    label: "Workflows",
    items: [
      { to: "loads", label: "Incoming loads", hint: "Post-demolition intake" },
      {
        to: "inspections",

        label: "Inspections",
        hint: "Photographs and review",
      },
    ],
  },
  {
    label: "Material intelligence",
    items: [
      {
        to: "inventory",

        label: "Inventory",
        hint: "Components by survey",
        also: ["inventory-items"],
      },
    ],
  },
  {
    label: "Organisation",
    items: [
      {
        to: "members",

        label: "Members",
        hint: "People and invitations",
        needs: "members.manage",
      },
    ],
  },
];

export const NAV_ITEMS: readonly NavItem[] = NAV_GROUPS.flatMap((g) => g.items);

export function visibleNav(role: Role): NavItem[] {
  return NAV_ITEMS.filter((item) => !item.needs || can(role, item.needs));
}

export function visibleGroups(role: Role): NavGroup[] {
  return NAV_GROUPS.map((g) => ({
    ...g,
    items: g.items.filter((item) => !item.needs || can(role, item.needs)),
  })).filter((g) => g.items.length > 0);
}
