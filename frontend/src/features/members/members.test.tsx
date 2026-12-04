import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { createMemoryRouter, type RouteObject } from "react-router";
import { RouterProvider } from "react-router/dom";

import { OrgLayout } from "../../app/OrgLayout";
import { Providers } from "../../app/providers";
import { RequireAuth } from "../../app/RequireAuth";
import { RequireRole } from "../../app/RequireRole";
import { routes } from "../../app/routes";
import { FakeBackend, membership, ORG_A } from "../../test/backend";
import { server } from "../../test/server";

import { MembersPage } from "./MembersPage";
import { invitationStatus, type Invitation, type Member } from "./queries";

const BASE = `*/api/v1/orgs/${ORG_A}`;
const FUTURE = "2099-01-01T00:00:00Z";
const PAST = "2026-01-01T00:00:00Z";

function problem(status: number, code: string, detail: string) {
  return HttpResponse.json(
    { title: "Problem", status, detail, code },
    { status, headers: { "content-type": "application/problem+json" } },
  );
}

function member(id: string, over: Partial<Member> = {}): Member {
  return {
    membership_id: id,
    user_id: `user-${id}`,
    email: `${id}@example.org`,
    display_name: `Person ${id}`,
    role: "operator",
    status: "active",
    created_at: "2026-12-01T09:00:00Z",
    ...over,
  };
}

function invitation(id: string, over: Partial<Invitation> = {}): Invitation {
  return {
    id,
    membership_id: `m-${id}`,
    email: `${id}@example.org`,
    role: "viewer",
    created_at: "2026-12-02T09:00:00Z",
    expires_at: FUTURE,
    accepted_at: null,
    revoked_at: null,
    ...over,
  };
}

/** The members and invitations API, in memory, with the backend's rules that the UI relies on. */
class MembersApi {
  members: Member[] = [
    member("me", { user_id: "u-1", display_name: "Ada Admin", role: "org_admin" }),
    member("bob", { display_name: "Bob Builder" }),
    member("old", { display_name: "Old Hand", status: "revoked" }),
  ];
  invitations: Invitation[] = [
    invitation("open"),
    invitation("late", { expires_at: PAST }),
    invitation("done", { accepted_at: "2026-12-02T10:00:00Z" }),
  ];
  bodies: { method: string; path: string; body: unknown }[] = [];
  emailDown = false;

  handlers() {
    const log = async (request: Request) => {
      const text = request.method === "DELETE" ? "" : await request.text();
      this.bodies.push({
        method: request.method,
        path: new URL(request.url).pathname,
        body: text ? JSON.parse(text) : null,
      });
    };
    return [
      http.get(`${BASE}/members`, () => HttpResponse.json(this.members)),
      http.get(`${BASE}/invitations`, () => HttpResponse.json(this.invitations)),
      http.patch(`${BASE}/members/:id`, async ({ request, params }) => {
        await log(request);
        const m = this.members.find((x) => x.membership_id === params["id"]);
        if (!m || m.status === "revoked") return problem(404, "not_found", "Member not found.");
        const { role } = (this.bodies.at(-1)?.body ?? {}) as { role: Member["role"] };
        if (m.role === "org_admin" && role !== "org_admin" && this.admins() <= 1) {
          return problem(
            409,
            "conflict",
            "An organisation must keep at least one active org_admin.",
          );
        }
        m.role = role;
        return new HttpResponse(null, { status: 204 });
      }),
      http.delete(`${BASE}/members/:id`, async ({ request, params }) => {
        await log(request);
        const m = this.members.find((x) => x.membership_id === params["id"]);
        if (!m || m.status === "revoked") return problem(404, "not_found", "Member not found.");
        if (m.role === "org_admin" && this.admins() <= 1) {
          return problem(
            409,
            "conflict",
            "An organisation must keep at least one active org_admin.",
          );
        }
        m.status = "revoked";
        return new HttpResponse(null, { status: 204 });
      }),
      http.post(`${BASE}/invitations`, async ({ request }) => {
        await log(request);
        const body = this.bodies.at(-1)?.body as { email: string; role: Invitation["role"] };
        const created = invitation("new", { email: body.email, role: body.role });
        this.invitations.unshift(created);
        if (this.emailDown) {
          return problem(
            503,
            "email_unavailable",
            "The invitation was created but e-mail delivery is not configured.",
          );
        }
        return HttpResponse.json(created, { status: 201 });
      }),
      http.post(`${BASE}/invitations/:id/revoke`, async ({ request, params }) => {
        await log(request);
        const inv = this.invitations.find((i) => i.id === params["id"]);
        if (!inv) return problem(404, "not_found", "Invitation not found.");
        if (inv.accepted_at || inv.revoked_at) {
          return problem(409, "conflict", "The invitation has already been accepted or revoked.");
        }
        inv.revoked_at = "2026-12-03T10:00:00Z";
        return new HttpResponse(null, { status: 204 });
      }),
    ];
  }

  private admins() {
    return this.members.filter((m) => m.role === "org_admin" && m.status === "active").length;
  }
}

/** The page as the lead will route it: org_admin only, inside the organisation layout. */
const membersRoute: RouteObject = {
  element: <RequireAuth />,
  children: [
    {
      path: "orgs/:orgId",
      element: <OrgLayout />,
      children: [
        {
          element: <RequireRole roles={["org_admin"]} />,
          children: [{ path: "members", element: <MembersPage /> }],
        },
      ],
    },
  ],
};

function boot(api = new MembersApi(), role: "org_admin" | "viewer" = "org_admin") {
  const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", role)] });
  server.use(...backend.handlers(), ...api.handlers());
  const router = createMemoryRouter([membersRoute, ...routes], {
    initialEntries: [`/orgs/${ORG_A}/members`],
  });
  render(
    <Providers retryDelay={0}>
      <RouterProvider router={router} />
    </Providers>,
  );
  return { api, backend, router };
}

const membersTable = () => screen.findByRole("table", { name: "Members" });
const invitationsTable = () => screen.findByRole("table", { name: "Invitations" });
const rowOf = async (table: Promise<HTMLElement>, text: string) => {
  const t = await table;
  const cell = await within(t).findByText(text);
  return cell.closest("tr") as HTMLElement;
};

describe("members page", () => {
  it("lists members with role and status, and invitations with derived status", async () => {
    boot();
    const bob = await rowOf(membersTable(), "Bob Builder");
    expect(within(bob).getByText("bob@example.org")).toBeInTheDocument();
    expect(within(bob).getByText("Operator")).toBeInTheDocument();
    expect(within(bob).getByText("active")).toBeInTheDocument();
    const me = await rowOf(membersTable(), "Ada Admin");
    expect(within(me).getByText("You")).toBeInTheDocument();

    const old = await rowOf(membersTable(), "Old Hand");
    expect(within(old).getByText("revoked")).toBeInTheDocument();
    expect(within(old).queryByRole("button")).not.toBeInTheDocument(); // no reactivate endpoint

    expect(
      within(await rowOf(invitationsTable(), "open@example.org")).getByText("open"),
    ).toBeVisible();
    const late = await rowOf(invitationsTable(), "late@example.org");
    expect(within(late).getByText("expired")).toBeVisible();
    expect(within(late).getByRole("button", { name: /Revoke/ })).toBeVisible();
    const done = await rowOf(invitationsTable(), "done@example.org");
    expect(within(done).getByText("accepted")).toBeVisible();
    expect(within(done).queryByRole("button")).not.toBeInTheDocument();
  });

  it("invites by email and role, and never shows a link", async () => {
    const { api } = boot();
    await userEvent.click(await screen.findByRole("button", { name: "Invite someone" }));
    const form = screen.getByRole("form", { name: "Invite someone" });
    await userEvent.type(within(form).getByLabelText("Email"), "new@example.org");
    await userEvent.selectOptions(within(form).getByLabelText("Role"), "reviewer");
    await userEvent.click(within(form).getByRole("button", { name: "Send invitation" }));

    await waitFor(() =>
      expect(api.bodies).toContainEqual({
        method: "POST",
        path: `/api/v1/orgs/${ORG_A}/invitations`,
        body: { email: "new@example.org", role: "reviewer", display_name: null },
      }),
    );
    expect(await screen.findByText(/Invitation e-mailed to new@example.org/)).toBeInTheDocument();
    expect(await rowOf(invitationsTable(), "new@example.org")).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Invite someone" })).not.toBeInTheDocument();
    expect(screen.queryByText(/token/i)).not.toBeInTheDocument();
  });

  it("checks the email before sending", async () => {
    const { api } = boot();
    await userEvent.click(await screen.findByRole("button", { name: "Invite someone" }));
    await userEvent.type(screen.getByLabelText("Email"), "not-an-email");
    await userEvent.click(screen.getByRole("button", { name: "Send invitation" }));
    expect(await screen.findByText("Enter a valid email address")).toBeInTheDocument();
    expect(api.bodies).toHaveLength(0);
  });

  it("says plainly when the invitation was created but could not be e-mailed", async () => {
    const api = new MembersApi();
    api.emailDown = true;
    boot(api);
    await userEvent.click(await screen.findByRole("button", { name: "Invite someone" }));
    await userEvent.type(screen.getByLabelText("Email"), "new@example.org");
    await userEvent.click(screen.getByRole("button", { name: "Send invitation" }));
    expect(await screen.findByText(/this server cannot send e-mail/)).toBeInTheDocument();
    // the list refreshes: the invitation exists and can be revoked
    expect(await rowOf(invitationsTable(), "new@example.org")).toBeInTheDocument();
  });

  it("revokes an open invitation after confirmation", async () => {
    const { api } = boot();
    const row = await rowOf(invitationsTable(), "open@example.org");
    await userEvent.click(within(row).getByRole("button", { name: /Revoke/ }));
    expect(api.bodies).toHaveLength(0); // nothing sent before confirming
    await userEvent.click(within(row).getByRole("button", { name: "Confirm revoke" }));
    await waitFor(() =>
      expect(api.bodies).toContainEqual({
        method: "POST",
        path: `/api/v1/orgs/${ORG_A}/invitations/open/revoke`,
        body: null,
      }),
    );
    const after = await rowOf(invitationsTable(), "open@example.org");
    expect(await within(after).findByText("revoked")).toBeInTheDocument();
  });

  it("changes a member's role", async () => {
    const { api } = boot();
    const bob = await rowOf(membersTable(), "Bob Builder");
    await userEvent.click(within(bob).getByRole("button", { name: /Change role/ }));
    await userEvent.selectOptions(
      within(bob).getByLabelText("New role for Bob Builder"),
      "reviewer",
    );
    await userEvent.click(within(bob).getByRole("button", { name: "Save role" }));
    await waitFor(() =>
      expect(api.bodies).toContainEqual({
        method: "PATCH",
        path: `/api/v1/orgs/${ORG_A}/members/bob`,
        body: { role: "reviewer" },
      }),
    );
    const after = await rowOf(membersTable(), "Bob Builder");
    expect(await within(after).findByText("Reviewer")).toBeInTheDocument();
  });

  it("shows the server's conflict when the last admin would be removed", async () => {
    const { api } = boot();
    const me = await rowOf(membersTable(), "Ada Admin");
    await userEvent.click(within(me).getByRole("button", { name: /Revoke access/ }));
    expect(within(me).getByText(/Revoke your own access/)).toBeInTheDocument();
    await userEvent.click(within(me).getByRole("button", { name: "Confirm revoke" }));
    expect(await within(me).findByRole("alert")).toHaveTextContent(
      "An organisation must keep at least one active org_admin.",
    );
    expect(api.members[0]!.status).toBe("active");
  });

  it("revokes a member after confirmation", async () => {
    const { api } = boot();
    const bob = await rowOf(membersTable(), "Bob Builder");
    await userEvent.click(within(bob).getByRole("button", { name: /Revoke access/ }));
    await userEvent.click(within(bob).getByRole("button", { name: "Confirm revoke" }));
    await waitFor(() =>
      expect(api.bodies).toContainEqual({
        method: "DELETE",
        path: `/api/v1/orgs/${ORG_A}/members/bob`,
        body: null,
      }),
    );
    const after = await rowOf(membersTable(), "Bob Builder");
    expect(await within(after).findByText("revoked")).toBeInTheDocument();
  });

  it("is not available to other roles", async () => {
    boot(new MembersApi(), "viewer");
    await waitFor(() =>
      expect(screen.queryByRole("table", { name: "Members" })).not.toBeInTheDocument(),
    );
    expect(screen.queryByRole("heading", { name: "Members", level: 1 })).not.toBeInTheDocument();
  });
});

describe("invitationStatus", () => {
  const now = new Date("2026-12-03T12:00:00Z");
  it("derives the status from the timestamps, accepted and revoked first", () => {
    expect(invitationStatus(invitation("a"), now)).toBe("open");
    expect(invitationStatus(invitation("a", { expires_at: PAST }), now)).toBe("expired");
    expect(invitationStatus(invitation("a", { expires_at: PAST, revoked_at: PAST }), now)).toBe(
      "revoked",
    );
    expect(invitationStatus(invitation("a", { revoked_at: PAST, accepted_at: PAST }), now)).toBe(
      "accepted",
    );
  });
});
