import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, setCsrfToken, unwrap } from "../../api/client";
import { ApiError } from "../../api/problem";
import type { Me } from "../../api/types";

export const meKey = ["me"] as const;
/** Set when a request failed with 401 while signed in: the login page says why. */
export const expiredKey = ["session", "expired"] as const;

async function fetchMe(): Promise<Me | null> {
  const { data, error, response } = await api.GET("/api/v1/auth/me");
  if (response.status === 401) return null; // not signed in (or the session ended)
  if (!response.ok || !data) {
    throw new ApiError(response.status, error && typeof error === "object" ? error : undefined);
  }
  return data;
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
