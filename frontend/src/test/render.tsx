import { render } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { RouterProvider } from "react-router/dom";

import { Providers } from "../app/providers";
import { routes } from "../app/routes";

import type { FakeBackend } from "./backend";
import { server } from "./server";

/** Render the real app (providers, routes, client) against a fake backend. */
export function renderApp(backend: FakeBackend, path = "/") {
  server.use(...backend.handlers());
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const view = render(
    <Providers retryDelay={0}>
      <RouterProvider router={router} />
    </Providers>,
  );
  return { router, ...view };
}
