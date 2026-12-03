import type { Role } from "../api/types";

/**
 * A mirror of the backend's role matrix (``identity/permissions.py``), used only to
 * decide which controls to show. The backend still decides every request: a hidden
 * control is a convenience, never the protection.
 */
export type Permission = "site.write" | "project.write" | "load.write" | "inspection.write";

const OPERATOR: readonly Permission[] = ["load.write", "inspection.write"];
const PROJECT_MANAGER: readonly Permission[] = [...OPERATOR, "site.write", "project.write"];

const MATRIX: Record<Role, readonly Permission[]> = {
  org_admin: PROJECT_MANAGER,
  project_manager: PROJECT_MANAGER,
  reviewer: OPERATOR,
  operator: OPERATOR,
  viewer: [],
};

export function can(role: Role, permission: Permission): boolean {
  return MATRIX[role].includes(permission);
}
