import { createContext, useContext } from "react";

import type { Me, Membership, Organization } from "../../api/types";

export interface OrgContextValue {
  orgId: string;
  membership: Membership;
  organization: Organization;
  me: Me;
}

export const OrgContext = createContext<OrgContextValue | null>(null);

export function useOrg(): OrgContextValue {
  const value = useContext(OrgContext);
  if (!value) throw new Error("useOrg needs an organisation route");
  return value;
}
