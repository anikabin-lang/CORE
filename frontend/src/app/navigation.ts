import type { Role } from "../api/types";
import type { TranslationKey } from "../i18n/I18nProvider";
import { can, type Permission } from "../lib/permissions";

export interface NavItem {
  to: string; // relative to /orgs/:orgId
  label: string;
  labelKey: TranslationKey;
  /** One line under the label: what the area is for. */
  hint: string;
  hintKey: TranslationKey;
  /** Other sections that belong to this item (detail pages living under another path). */
  also?: readonly string[];
  /** Shown only to roles with this permission. A hint only: the backend decides. */
  needs?: Permission;
}

export interface NavGroup {
  label: string;
  labelKey: TranslationKey;
  items: readonly NavItem[];
}

/** The workspace, ordered by how site teams work: primary overview and inspections first, records in More. */
export const NAV_GROUPS: readonly NavGroup[] = [
  {
    label: "Workspace",
    labelKey: "nav.groups.workspace",
    items: [
      {
        to: "",
        label: "Home",
        labelKey: "nav.home",
        hint: "Start an inspection or continue work",
        hintKey: "nav.homeHint",
      },
    ],
  },
  {
    label: "Workflows",
    labelKey: "nav.groups.workflows",
    items: [
      {
        to: "projects",
        label: "Projects",
        labelKey: "nav.projects",
        hint: "Projects, buildings, surveys",
        hintKey: "nav.projectsHint",
        also: ["buildings", "surveys"],
      },
      {
        to: "inspections",
        label: "Inspections",
        labelKey: "nav.inspections",
        hint: "Photos, videos, AI analysis and review",
        hintKey: "nav.inspectionsHint",
      },
    ],
  },
  {
    label: "Records",
    labelKey: "nav.groups.records",
    items: [
      {
        to: "loads",
        label: "Incoming loads",
        labelKey: "nav.loads",
        hint: "Post-demolition intake",
        hintKey: "nav.loadsHint",
      },
      {
        to: "sites",
        label: "Sites",
        labelKey: "nav.sites",
        hint: "Demolition sites and facilities",
        hintKey: "nav.sitesHint",
      },
    ],
  },
  {
    label: "Material intelligence",
    labelKey: "nav.groups.intelligence",
    items: [
      {
        to: "inventory",
        label: "Inventory",
        labelKey: "nav.inventory",
        hint: "Components by survey",
        hintKey: "nav.inventoryHint",
        also: ["inventory-items"],
      },
    ],
  },
  {
    label: "Organisation",
    labelKey: "nav.groups.organisation",
    items: [
      {
        to: "members",
        label: "Members",
        labelKey: "nav.members",
        hint: "People and invitations",
        hintKey: "nav.membersHint",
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
