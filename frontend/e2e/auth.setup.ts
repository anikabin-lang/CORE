import fs from "node:fs";
import path from "node:path";

import { request as requests, test as setup } from "@playwright/test";

import {
  ADMIN_STATE,
  DISPOSABLE,
  EMAIL,
  ensureSession,
  PASSWORD,
  VIEWER_EMAIL,
  VIEWER_PASSWORD,
  VIEWER_STATE,
} from "./support";

/**
 * Signs in once per run and saves the sessions, so the suite stays far below the login
 * throttle (per account and per IP, D-023) instead of signing in for every test.
 */
setup("sign in", async ({ baseURL }) => {
  fs.mkdirSync(path.dirname(ADMIN_STATE), { recursive: true });
  if (!DISPOSABLE) {
    fs.writeFileSync(ADMIN_STATE, JSON.stringify({ cookies: [], origins: [] }));
    fs.writeFileSync(VIEWER_STATE, JSON.stringify({ cookies: [], origins: [] }));
    return;
  }
  for (const [email, password, file] of [
    [EMAIL, PASSWORD, ADMIN_STATE],
    [VIEWER_EMAIL, VIEWER_PASSWORD, VIEWER_STATE],
  ] as const) {
    const ctx = await requests.newContext({ baseURL });
    if (email) await ensureSession(ctx, email, password);
    await ctx.storageState({ path: file });
    await ctx.dispose();
  }
});
