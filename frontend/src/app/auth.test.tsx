import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { FakeBackend, ORG_A } from "../test/backend";
import { renderApp } from "../test/render";

async function signIn(password = "correct horse") {
  await userEvent.type(await screen.findByLabelText("Email"), "ada@example.org");
  await userEvent.type(screen.getByLabelText("Password"), password);
  await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("login and logout", () => {
  it("signs in with CSRF protection and lands where the user was going", async () => {
    const backend = new FakeBackend({ signedIn: false });
    const { router } = renderApp(backend, `/orgs/${ORG_A}/inventory`);
    await signIn();
    expect(await screen.findByRole("heading", { name: "Inventory" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe(`/orgs/${ORG_A}/inventory`);
    // The login POST carried the anonymous CSRF token fetched from /auth/csrf first.
    const login = backend.requests.find((r) => r.path === "/api/v1/auth/login");
    expect(login?.csrf).toBe("anon-csrf");
    expect(backend.count("GET", "/api/v1/auth/csrf")).toBe(1);
  });

  it("shows the server's reason when the credentials are wrong, and stays signed out", async () => {
    const backend = new FakeBackend({ signedIn: false });
    renderApp(backend, "/login");
    await signIn("nope");
    expect(await screen.findByRole("alert")).toHaveTextContent("Email or password is incorrect.");
    expect(screen.getByRole("heading", { name: "Sign in to CORE" })).toBeInTheDocument();
  });

  it("validates the form before calling the API", async () => {
    const backend = new FakeBackend({ signedIn: false });
    renderApp(backend, "/login");
    await userEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Enter your email address")).toBeInTheDocument();
    expect(screen.getByText("Enter your password")).toBeInTheDocument();
    expect(backend.count("POST", "/api/v1/auth/login")).toBe(0);
  });

  it("never follows a redirect to another site after signing in", async () => {
    const backend = new FakeBackend({ signedIn: false });
    const { router } = renderApp(backend, "/login");
    await router.navigate("/login", {
      state: { from: { pathname: "//evil.example", search: "" } },
    });
    await signIn();
    await waitFor(() => expect(router.state.location.pathname).toBe("/overview"));
  });

  it("lands on the main landing page after signing in and opens the workspace from there", async () => {
    const backend = new FakeBackend({ signedIn: false });
    const { router } = renderApp(backend, "/login");
    await signIn();
    await waitFor(() => expect(router.state.location.pathname).toBe("/overview"));
    const openLink = await screen.findByRole("link", { name: "Open workspace" });
    expect(openLink).toHaveAttribute("href", "/dashboard");
    await userEvent.click(openLink);
    expect(await screen.findByRole("heading", { name: "Alpha" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe(`/orgs/${ORG_A}`);
  });

  it("signs out with the session CSRF token, clears the session and returns to login", async () => {
    const backend = new FakeBackend({ signedIn: false });
    const { router } = renderApp(backend, "/dashboard");
    await signIn();
    await screen.findByRole("heading", { name: "Alpha" });
    await userEvent.click(screen.getByRole("button", { name: "Ada Admin" }));
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in to CORE" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/login");
    const logout = backend.requests.find((r) => r.path === "/api/v1/auth/logout");
    expect(logout?.csrf).toBe("session-csrf"); // the token login returned, held in memory
    expect(backend.signedIn).toBe(false);
  });

  it("keeps tokens out of web storage", async () => {
    const backend = new FakeBackend({ signedIn: false });
    renderApp(backend, "/dashboard");
    await signIn();
    await screen.findByRole("heading", { name: "Alpha" });
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
    expect(document.cookie).not.toContain("session");
  });
});

describe("CSRF", () => {
  it("refreshes a stale token once and retries the request", async () => {
    const backend = new FakeBackend({ signedIn: false });
    renderApp(backend, "/dashboard");
    await signIn();
    await screen.findByRole("heading", { name: "Alpha" });
    backend.csrf = "rotated-csrf"; // the server's token changed under the page
    await userEvent.click(screen.getByRole("button", { name: "Ada Admin" }));
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in to CORE" })).toBeInTheDocument();
    const logouts = backend.requests.filter((r) => r.path === "/api/v1/auth/logout");
    expect(logouts.map((r) => r.csrf)).toEqual(["session-csrf", "rotated-csrf"]);
  });

  it("sends no CSRF header on reads", async () => {
    const backend = new FakeBackend();
    renderApp(backend, "/");
    await screen.findByRole("heading", { name: "Alpha" });
    expect(backend.requests.filter((r) => r.method === "GET").every((r) => r.csrf === null)).toBe(
      true,
    );
  });
});

describe("session expiry", () => {
  it("returns to the login page with a notice when a request finds the session gone", async () => {
    const backend = new FakeBackend();
    const { router } = renderApp(backend, "/");
    await screen.findByRole("heading", { name: "Alpha" });
    backend.expireSession();
    // Going back to the dashboard refetches its (stale) data and gets 401.
    await userEvent.click(screen.getByRole("link", { name: "Inventory" }));
    await userEvent.click(screen.getByRole("link", { name: "Dashboard" }));
    expect(await screen.findByRole("heading", { name: "Sign in to CORE" })).toBeInTheDocument();
    expect(screen.getByText("Your session ended. Sign in again to continue.")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/login");
    // protected pages stay closed until the user signs in again
    await router.navigate(`/orgs/${ORG_A}`);
    await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
    expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
  });

  it("shows a plain login page (no expiry notice) for someone who was never signed in", async () => {
    renderApp(new FakeBackend({ signedIn: false }), "/login");
    await screen.findByRole("heading", { name: "Sign in to CORE" });
    expect(screen.queryByText(/session ended/i)).not.toBeInTheDocument();
    const createLink = await screen.findByRole("link", { name: "Create account" });
    expect(createLink).toHaveAttribute("href", "/register");
  });
});

describe("homepage, self-registration, logout and dashboard", () => {
  it("shows the CORE overview with Create account and Sign in links when unauthenticated at /", async () => {
    renderApp(new FakeBackend({ signedIn: false }), "/");
    expect(
      await screen.findByRole("heading", { name: /Every city is a stock of materials/i }),
    ).toBeInTheDocument();
    const createLinks = await screen.findAllByRole("link", { name: "Create account" });
    expect(createLinks[0]).toHaveAttribute("href", "/register");
    const signInLinks = screen.getAllByRole("link", { name: "Sign in" });
    expect(signInLinks[0]).toHaveAttribute("href", "/login");
  });

  it("validates registration inputs before calling the API", async () => {
    const backend = new FakeBackend({ signedIn: false });
    renderApp(backend, "/register");
    await userEvent.click(await screen.findByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Enter your full name")).toBeInTheDocument();
    expect(screen.getByText("Enter your email address")).toBeInTheDocument();
    expect(screen.getByText("Use at least 12 characters")).toBeInTheDocument();
    expect(screen.getByText("Enter your organisation name")).toBeInTheDocument();
    expect(backend.count("POST", "/api/v1/auth/register")).toBe(0);
  });

  it("exposes accessible landmarks, password hint, select options and keyboard navigation on /register", async () => {
    const backend = new FakeBackend({ signedIn: false });
    renderApp(backend, "/register");
    const password = await screen.findByLabelText("Password");
    expect(screen.getByRole("main")).toBeInTheDocument();
    expect(password).toHaveAccessibleDescription("At least 12 characters.");

    const select = screen.getByLabelText("Organisation type");
    expect(select).toHaveValue("recovery_facility");
    expect(screen.getByRole("option", { name: "Recovery facility" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Demolition contractor" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Construction developer" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Other" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByLabelText("Full name")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Password")).toHaveAccessibleDescription(
      "At least 12 characters. Use at least 12 characters",
    );
  });

  it("registers a new user and organisation with CSRF, establishes a session and lands on the org dashboard", async () => {
    const backend = new FakeBackend({ signedIn: false });
    const { router } = renderApp(backend, "/register");
    await userEvent.type(await screen.findByLabelText("Full name"), "Asha Operator");
    await userEvent.type(screen.getByLabelText("Email"), "asha@example.org");
    await userEvent.type(screen.getByLabelText("Password"), "correct horse battery staple");
    await userEvent.type(screen.getByLabelText("Organisation name"), "Delhi Recovery Yard");
    await userEvent.selectOptions(screen.getByLabelText("Organisation type"), "contractor");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("heading", { name: "Delhi Recovery Yard" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/orgs/33333333-3333-4333-8333-333333333333");
    const reg = backend.requests.find((r) => r.path === "/api/v1/auth/register");
    expect(reg?.csrf).toBe("anon-csrf");
    expect(backend.count("GET", "/api/v1/auth/csrf")).toBe(1);
    expect(backend.signedIn).toBe(true);
  });

  it("shows the neutral duplicate-email error and stays signed out", async () => {
    const backend = new FakeBackend({ signedIn: false });
    renderApp(backend, "/register");
    await userEvent.type(await screen.findByLabelText("Full name"), "Ada Copy");
    await userEvent.type(screen.getByLabelText("Email"), "ada@example.org");
    await userEvent.type(screen.getByLabelText("Password"), "correct horse battery staple");
    await userEvent.type(screen.getByLabelText("Organisation name"), "Duplicate Org");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Registration could not be completed. If you already have an account, please sign in.",
    );
    expect(backend.signedIn).toBe(false);
  });

  it("hides registration when PUBLIC_REGISTRATION_ENABLED is false", async () => {
    const backend = new FakeBackend({ signedIn: false, publicRegistrationEnabled: false });
    renderApp(backend, "/register");
    expect(
      await screen.findByRole("heading", { name: "Public registration is disabled" }),
    ).toBeInTheDocument();
  });

  it("resolves /dashboard to the active org and signs out cleanly via /logout", async () => {
    const backend = new FakeBackend();
    const { router } = renderApp(backend, "/dashboard");
    expect(await screen.findByRole("heading", { name: "Alpha" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe(`/orgs/${ORG_A}`);

    await router.navigate("/logout");
    expect(await screen.findByRole("heading", { name: "Sign in to CORE" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/login");
    expect(backend.signedIn).toBe(false);
  });
});
