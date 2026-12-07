import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, beforeEach } from "vitest";

import { setCsrfToken, setUnauthorizedHandler } from "../api/client";

import { server } from "./server";

// Async queries wait up to 10 s (default 1 s) so a busy CI runner or laptop does not cause flakes.
configure({ asyncUtilTimeout: 10_000 });

// jsdom has no 2D canvas: say so quietly (null, as a browser without one would) instead of
// logging "not implemented" for every canvas-drawing component under test
HTMLCanvasElement.prototype.getContext = () => null;

beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterAll(() => server.close());

beforeEach(() => {
  setCsrfToken(null);
  setUnauthorizedHandler(null);
});

afterEach(() => {
  cleanup();
  server.resetHandlers();
  localStorage.clear();
  sessionStorage.clear();
  document.documentElement.lang = "en";
});
