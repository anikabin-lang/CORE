import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, setCsrfToken, unwrap } from "../../api/client";
import { ApiError } from "../../api/problem";
import type { Me } from "../../api/types";

export const meKey = ["me"] as const;
export const authOptionsKey = ["auth", "options"] as const;
/** Set when a request failed with 401 while signed in: the login page says why. */
export const expiredKey = ["session", "expired"] as const;

export interface AuthOptions {
  public_registration_enabled: boolean;
}

async function fetchAuthOptions(): Promise<AuthOptions> {
  return unwrap(api.GET("/api/v1/auth/options"));
}

export function useAuthOptions() {
  return useQuery({
    queryKey: authOptionsKey,
    queryFn: fetchAuthOptions,
    staleTime: 60_000,
    retry: false,
  });
}

/** ``/auth/session`` answers 200 with the user or ``null``, so checking costs a signed-out
 *  visitor no failed request (D-055). */
async function fetchMe(): Promise<Me | null> {
  const { data, error, response } = await api.GET("/api/v1/auth/session");
  if (!response.ok) {
    throw new ApiError(response.status, error && typeof error === "object" ? error : undefined);
  }
  return data ?? null;
}

/** The signed-in user and memberships (the backend decides who that is). ``null`` = signed out. */
export function useMe() {
  return useQuery({ queryKey: meKey, queryFn: fetchMe, staleTime: 60_000, retry: false });
}

export interface LoginInput {
  email: string;
  password: string;
}

export function useLogin() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: LoginInput) => unwrap(api.POST("/api/v1/auth/login", { body })),
    onSuccess: ({ csrf_token, user, memberships }) => {
      setCsrfToken(csrf_token); // in memory only
      client.removeQueries({ queryKey: expiredKey });
      client.setQueryData(meKey, { user, memberships });
    },
  });
}

export type OrganizationKind = "recovery_facility" | "contractor" | "developer" | "other";

export interface RegisterInput {
  full_name: string;
  email: string;
  password: string;
  organization_name: string;
  organization_kind: OrganizationKind;
}

export function useRegister() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: RegisterInput) => unwrap(api.POST("/api/v1/auth/register", { body })),
    onSuccess: ({ csrf_token, user, memberships }) => {
      client.clear();
      setCsrfToken(csrf_token); // in memory only
      client.removeQueries({ queryKey: expiredKey });
      client.setQueryData(meKey, { user, memberships });
    },
  });
}

export interface AcceptInvitationInput {
  token: string;
  /** Required when the invited account has no password yet (min. 12 characters); ignored otherwise. */
  password?: string | null;
  display_name?: string | null;
}

/**
 * Accept an invitation. Success starts a new session for the invited account, which may
 * not be the account that was signed in, so every cached query is dropped first.
 */
export function useAcceptInvitation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: AcceptInvitationInput) =>
      unwrap(api.POST("/api/v1/auth/invitations/accept", { body })),
    onSuccess: ({ csrf_token, user, memberships }) => {
      client.clear();
      setCsrfToken(csrf_token); // in memory only
      client.setQueryData(meKey, { user, memberships });
    },
    onError: (error) => {
      // A 401 here (invitation_requires_login) is not an ended session, but the client's
      // global 401 handler treats it as one: undo that and ask the server who is signed in.
      if (error instanceof ApiError && error.status === 401) {
        client.removeQueries({ queryKey: expiredKey });
        void client.invalidateQueries({ queryKey: meKey });
      }
    },
  });
}

export function useLogout() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const { response } = await api.POST("/api/v1/auth/logout");
      // 401 means the session was already gone: signed out either way.
      if (!response.ok && response.status !== 401) throw new ApiError(response.status, undefined);
    },
    onSettled: () => {
      setCsrfToken(null);
      client.clear(); // no organisation data survives a sign-out
      client.setQueryData(meKey, null);
    },
  });
}
