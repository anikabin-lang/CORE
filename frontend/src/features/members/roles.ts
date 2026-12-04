import type { Role } from "../../api/types";

const LABELS: Record<Role, string> = {
  org_admin: "Organisation admin",
  project_manager: "Project manager",
  reviewer: "Reviewer",
  operator: "Operator",
  viewer: "Viewer",
};

export const roleLabel = (role: Role): string => LABELS[role];
