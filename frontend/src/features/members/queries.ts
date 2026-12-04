import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import { ApiError } from "../../api/problem";
import type { components } from "../../api/schema";
import type { Role } from "../../api/types";
import { meKey } from "../auth/queries";
import { orgKey } from "../organizations/queries";

export type Member = components["schemas"]["MemberOut"];
export type Invitation = components["schemas"]["InvitationOut"];
export type InvitationCreate = components["schemas"]["InvitationCreate"];

export const ROLES: readonly Role[] = [
  "org_admin",
  "project_manager",
  "reviewer",
  "operator",
  "viewer",
];

/** The backend sends no invitation status: it follows from the timestamps, in this order. */
export type InvitationStatus = "accepted" | "revoked" | "expired" | "open";

export function invitationStatus(inv: Invitation, now: Date = new Date()): InvitationStatus {
  if (inv.accepted_at) return "accepted";
  if (inv.revoked_at) return "revoked";
  if (new Date(inv.expires_at) < now) return "expired";
  return "open";
}

/** Both lists are plain arrays (not cursor pages): the whole organisation in one response. */
export function useMembers(orgId: string) {
  return useQuery({
    queryKey: orgKey(orgId, "members"),
    queryFn: () =>
      unwrap(api.GET("/api/v1/orgs/{org_id}/members", { params: { path: { org_id: orgId } } })),
  });
}

export function useInvitations(orgId: string) {
  return useQuery({
    queryKey: orgKey(orgId, "invitations"),
    queryFn: () =>
      unwrap(api.GET("/api/v1/orgs/{org_id}/invitations", { params: { path: { org_id: orgId } } })),
  });
}

/** For 204 responses: openapi-fetch gives no data, so only the status matters. */
async function noContent(result: Promise<{ error?: unknown; response: Response }>) {
  const { error, response } = await result;
  if (!response.ok) {
    throw new ApiError(response.status, error && typeof error === "object" ? error : undefined);
  }
}

/** Members and invitations change together (revoking a member revokes its open invitations). */
function useRefreshMembership(orgId: string) {
  const client = useQueryClient();
  return () =>
    Promise.all([
      client.invalidateQueries({ queryKey: orgKey(orgId, "members") }),
      client.invalidateQueries({ queryKey: orgKey(orgId, "invitations") }),
      // The signed-in user's own role may have changed: navigation and guards read /me.
      client.invalidateQueries({ queryKey: meKey }),
    ]);
}

export function useChangeRole(orgId: string) {
  const refresh = useRefreshMembership(orgId);
  return useMutation({
    mutationFn: ({ membershipId, role }: { membershipId: string; role: Role }) =>
      noContent(
        api.PATCH("/api/v1/orgs/{org_id}/members/{membership_id}", {
          params: { path: { org_id: orgId, membership_id: membershipId } },
          body: { role },
        }),
      ),
    onSettled: refresh,
  });
}

export function useRevokeMember(orgId: string) {
  const refresh = useRefreshMembership(orgId);
  return useMutation({
    mutationFn: (membershipId: string) =>
      noContent(
        api.DELETE("/api/v1/orgs/{org_id}/members/{membership_id}", {
          params: { path: { org_id: orgId, membership_id: membershipId } },
        }),
      ),
    onSettled: refresh,
  });
}

export function useCreateInvitation(orgId: string) {
  const refresh = useRefreshMembership(orgId);
  return useMutation({
    mutationFn: (body: InvitationCreate) =>
      unwrap(
        api.POST("/api/v1/orgs/{org_id}/invitations", {
          params: { path: { org_id: orgId } },
          body,
        }),
      ),
    // Also on error: a 503 email_unavailable means the invitation exists but was not sent.
    onSettled: refresh,
  });
}

export function useRevokeInvitation(orgId: string) {
  const refresh = useRefreshMembership(orgId);
  return useMutation({
    mutationFn: (invitationId: string) =>
      noContent(
        api.POST("/api/v1/orgs/{org_id}/invitations/{invitation_id}/revoke", {
          params: { path: { org_id: orgId, invitation_id: invitationId } },
        }),
      ),
    onSettled: refresh,
  });
}
