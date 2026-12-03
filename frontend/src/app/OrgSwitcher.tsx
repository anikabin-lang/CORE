import { useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router";

import { useOrg } from "../features/organizations/OrgContext";

/** Switching moves to the same section of another organisation and drops the old one's cache. */
export function OrgSwitcher() {
  const { orgId, me } = useOrg();
  const navigate = useNavigate();
  const location = useLocation();
  const client = useQueryClient();
  // Only the section: a record id from one organisation means nothing in another.
  const section = location.pathname.split("/")[3] ?? "";

  function change(next: string) {
    if (next === orgId) return;
    client.removeQueries({ queryKey: ["org", orgId] });
    void navigate(`/orgs/${next}${section ? `/${section}` : ""}`);
  }

  return (
    <label>
      <span className="visually-hidden">Organisation</span>
      <select
        value={orgId}
        onChange={(e) => change(e.target.value)}
        disabled={me.memberships.length < 2}
        style={{ minHeight: "var(--tap)", font: "inherit", maxWidth: "14rem" }}
      >
        {me.memberships.map((m) => (
          <option key={m.organization_id} value={m.organization_id}>
            {m.organization_name}
          </option>
        ))}
      </select>
    </label>
  );
}
