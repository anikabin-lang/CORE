import type { Role } from "../api/types";

/**
 * A mirror of the backend's role matrix (``identity/permissions.py``), used only to
 * decide which controls to show. The backend still decides every request: a hidden
 * control is a convenience, never the protection.
 */
export type Permission =
  | "members.manage"
  | "site.write"
  | "project.write"
  | "load.write"
  | "inspection.write"
  | "review.submit"
  | "inventory.write";

const OPERATOR: readonly Permission[] = ["load.write", "inspection.write"];
const REVIEWER: readonly Permission[] = [...OPERATOR, "review.submit", "inventory.write"];
const PROJECT_MANAGER: readonly Permission[] = [...REVIEWER, "site.write", "project.write"];

const MATRIX: Record<Role, readonly Permission[]> = {
  org_admin: [...PROJECT_MANAGER, "members.manage"],
  project_manager: PROJECT_MANAGER,
  reviewer: REVIEWER,
  operator: OPERATOR,
  viewer: [],
};

export function can(role: Role, permission: Permission): boolean {
  return MATRIX[role].includes(permission);
}
