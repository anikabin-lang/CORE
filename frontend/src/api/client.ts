import createClient from "openapi-fetch";

import { ApiError, type Problem } from "./problem";
import type { paths } from "./schema";

/**
 * The only place that talks HTTP. Authentication is the backend's session cookie
 * (HttpOnly, never readable here); CSRF is the double-submit token the backend
 * returns from login and ``/auth/csrf``, kept in memory only and sent as
 * ``X-CSRF-Token`` on every unsafe request. Nothing is written to web storage.
 */
// Absolute, so the same code runs in the browser and under test (Node fetch needs a full URL).
const ORIGIN = globalThis.location?.origin ?? "http://localhost";
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);
const CSRF_HEADER = "X-CSRF-Token";
const AUTH_QUIET = [
  "/api/v1/auth/login",
  "/api/v1/auth/register",
  "/api/v1/auth/me",
  "/api/v1/auth/session",
  "/api/v1/auth/csrf",
  "/api/v1/auth/options",
  // a 401 here means "sign in first", not "your session ended"
  "/api/v1/auth/invitations/accept",
];

let csrfToken: string | null = null;
let unauthorizedHandler: (() => void) | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

/** Called when a request that needed a session gets ``401`` (the session expired). */
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

async function fetchCsrfToken(): Promise<string> {
  const response = await fetch(`${ORIGIN}/api/v1/auth/csrf`, { credentials: "same-origin" });
  if (!response.ok) throw new ApiError(response.status, undefined);
  const body = (await response.json()) as { csrf_token: string };
  csrfToken = body.csrf_token;
  return csrfToken;
}

async function isCsrfFailure(response: Response): Promise<boolean> {
  if (response.status !== 403) return false;
  try {
    const body = (await response.clone().json()) as Problem;
    return body.code === "csrf_failed";
  } catch {
    return false;
  }
}

async function apiFetch(request: Request): Promise<Response> {
  const unsafe = !SAFE_METHODS.has(request.method);
  const spare = unsafe ? request.clone() : null;
  if (unsafe) request.headers.set(CSRF_HEADER, csrfToken ?? (await fetchCsrfToken()));

  let response = await fetch(request);
  if (spare && (await isCsrfFailure(response))) {
    // The token was stale (a new session, or a restarted tab): refresh it once.
    spare.headers.set(CSRF_HEADER, await fetchCsrfToken());
    response = await fetch(spare);
  }
  if (response.status === 401 && !AUTH_QUIET.some((path) => request.url.endsWith(path))) {
    unauthorizedHandler?.();
  }
  return response;
}

export const api = createClient<paths>({
  baseUrl: ORIGIN,
  credentials: "same-origin",
  fetch: apiFetch,
});

interface Result<T> {
  data?: T;
  error?: unknown;
  response: Response;
}

/** Resolve to the data of an openapi-fetch result, or throw an ``ApiError``. */
export async function unwrap<T>(result: Promise<Result<T>>): Promise<T> {
  const { data, error, response } = await result;
  if (!response.ok || data === undefined) {
    throw new ApiError(response.status, error && typeof error === "object" ? error : undefined);
  }
  return data;
}
