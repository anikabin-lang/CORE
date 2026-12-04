import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { createMemoryRouter, type RouteObject } from "react-router";
import { RouterProvider } from "react-router/dom";

import { Providers } from "../../app/providers";
import { routes } from "../../app/routes";
import { FakeBackend, ORG_A, membership } from "../../test/backend";
import { OpsBackend } from "../../test/ops";
import { server } from "../../test/server";

import { AcceptInvitationPage, invitationToken } from "./AcceptInvitationPage";

const TOKEN = "tok_abcdefghijklmnopqrstuvwxyz0123456789";
const PASSWORD = "a long enough password";

function problem(status: number, code: string, detail: string, field?: string) {
  return HttpResponse.json(
    {
      title: "Problem",
      status,
      detail,
      code,
      ...(field ? { errors: [{ field, message: "required" }] } : {}),
    },
    { status, headers: { "content-type": "application/problem+json" } },
  );
}

/** The public route as the lead will add it. */
const acceptRoute: RouteObject = { path: "/invitations/accept", element: <AcceptInvitationPage /> };

function boot(options: { signedIn?: boolean; respond?: (body: unknown) => Response | null } = {}) {
  const backend = new FakeBackend({ signedIn: options.signedIn ?? false, memberships: [] });
  const sent: unknown[] = [];
  server.use(
    ...backend.handlers(),
    ...new OpsBackend(backend).handlers(),
    http.post("*/api/v1/auth/invitations/accept", async ({ request }) => {
      const body = await request.json();
      sent.push(body);
      const custom = options.respond?.(body);
      if (custom) return custom;
      backend.signedIn = true;
      backend.memberships = [membership(ORG_A, "Alpha", "operator")];
      backend.knownOrgs.add(ORG_A);
      backend.csrf = "session-csrf";
      return HttpResponse.json({ ...backend.me, csrf_token: "session-csrf" });
    }),
  );
  const router = createMemoryRouter([acceptRoute, ...routes], {
    initialEntries: [`/invitations/accept#token=${TOKEN}`],
  });
  render(
    <Providers retryDelay={0}>
      <RouterProvider router={router} />
    </Providers>,
  );
  return { backend, router, sent };
}

async function fillNewAccount(password = PASSWORD, confirm = password) {
  await userEvent.type(await screen.findByLabelText("Password"), password);
  await userEvent.type(screen.getByLabelText("Repeat password"), confirm);
}

describe("accepting an invitation", () => {
  it("reads the token from the link's fragment (or query)", () => {
    expect(invitationToken(`#token=${TOKEN}`, "")).toBe(TOKEN);
    expect(invitationToken("", `?token=${TOKEN}`)).toBe(TOKEN);
    expect(invitationToken("", "")).toBeNull();
    expect(invitationToken("#token=", "")).toBeNull();
  });

  it("creates the account, signs in and opens the organisation just joined", async () => {
    const { router, sent } = boot();
    expect(await screen.findByRole("heading", { name: "Join your team on CORE" })).toBeVisible();
    await userEvent.type(screen.getByLabelText("Your name (optional)"), "Nia New");
    await fillNewAccount();
    await userEvent.click(screen.getByRole("button", { name: "Accept invitation" }));

    await waitFor(() => expect(router.state.location.pathname).toBe(`/orgs/${ORG_A}`));
    expect(sent).toEqual([{ token: TOKEN, password: PASSWORD, display_name: "Nia New" }]);
    expect(await screen.findByRole("heading", { level: 1, name: "Alpha" })).toBeInTheDocument();
  });

  it("checks the password before sending", async () => {
    const { sent } = boot();
    await fillNewAccount("short", "short");
    await userEvent.click(screen.getByRole("button", { name: "Accept invitation" }));
    expect(await screen.findByText("Use at least 12 characters")).toBeInTheDocument();

    await userEvent.clear(screen.getByLabelText("Password"));
    await userEvent.clear(screen.getByLabelText("Repeat password"));
    await fillNewAccount(PASSWORD, `${PASSWORD}!`);
    await userEvent.click(screen.getByRole("button", { name: "Accept invitation" }));
    expect(await screen.findByText("The passwords do not match")).toBeInTheDocument();
    expect(sent).toHaveLength(0);
  });

  it("explains an invalid, expired or used invitation", async () => {
    boot({
      respond: () =>
        problem(
          400,
          "invitation_invalid",
          "This invitation is invalid, has expired or has already been used.",
        ),
    });
    await fillNewAccount();
    await userEvent.click(screen.getByRole("button", { name: "Accept invitation" }));
    expect(
      await screen.findByRole("heading", { name: "This invitation cannot be used" }),
    ).toBeVisible();
    expect(screen.getByRole("alert")).toHaveTextContent(
      /expired, was revoked or has already been used/,
    );
    expect(screen.getByRole("link", { name: "Go to sign in" })).toHaveAttribute("href", "/login");
  });

  it("shows the invalid state without calling the API when the link has no token", async () => {
    const backend = new FakeBackend({ signedIn: false });
    let calls = 0;
    server.use(
      ...backend.handlers(),
      http.post("*/api/v1/auth/invitations/accept", () => {
        calls++;
        return HttpResponse.json({});
      }),
    );
    const router = createMemoryRouter([acceptRoute, ...routes], {
      initialEntries: ["/invitations/accept"],
    });
    render(
      <Providers retryDelay={0}>
        <RouterProvider router={router} />
      </Providers>,
    );
    expect(
      await screen.findByRole("heading", { name: "This invitation cannot be used" }),
    ).toBeVisible();
    expect(calls).toBe(0);
  });

  it("asks an existing account to sign in first", async () => {
    boot({
      respond: () =>
        problem(
          401,
          "invitation_requires_login",
          "Sign in as the invited account, then accept the invitation.",
        ),
    });
    await fillNewAccount();
    await userEvent.click(screen.getByRole("button", { name: "Accept invitation" }));
    expect(await screen.findByRole("heading", { name: "Sign in to accept" })).toBeVisible();
    expect(screen.getByRole("link", { name: "Go to sign in" })).toBeVisible();
  });

  it("accepts with the current session when already signed in", async () => {
    const { router, sent, backend } = boot({ signedIn: true });
    backend.memberships = [];
    expect(await screen.findByText(/You are signed in as/)).toHaveTextContent(
      "Ada Admin (ada@example.org)",
    );
    expect(screen.queryByLabelText("Password")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Accept invitation" }));
    await waitFor(() => expect(router.state.location.pathname).toBe(`/orgs/${ORG_A}`));
    expect(sent).toEqual([{ token: TOKEN }]);
  });

  it("asks for a password when the invitation is for a new account", async () => {
    let first = true;
    const { sent } = boot({
      signedIn: true,
      respond: () => {
        if (!first) return null;
        first = false;
        return problem(
          422,
          "validation_failed",
          "Choose a password to finish setting up your account.",
          "password",
        );
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Accept invitation" }));
    expect(await screen.findByRole("heading", { name: "Join your team on CORE" })).toBeVisible();
    await fillNewAccount();
    await userEvent.click(screen.getByRole("button", { name: "Accept invitation" }));
    await waitFor(() => expect(sent).toHaveLength(2));
    expect(sent[1]).toMatchObject({ token: TOKEN, password: PASSWORD });
  });
});
