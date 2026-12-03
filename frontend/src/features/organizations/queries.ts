import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";

/** Org-scoped query keys all start with ["org", orgId] so a switch can drop one organisation. */
export const orgKey = (orgId: string, ...rest: unknown[]) => ["org", orgId, ...rest] as const;

/** Asks the server about the organisation: membership shown by /me is not enough on its own. */
export function useOrganization(orgId: string | null) {
  return useQuery({
    queryKey: orgKey(orgId ?? "none", "organization"),
    queryFn: () =>
      unwrap(api.GET("/api/v1/orgs/{org_id}", { params: { path: { org_id: orgId ?? "" } } })),
    enabled: orgId !== null, // never ask about an organisation the user is not a member of
    retry: false,
  });
}
