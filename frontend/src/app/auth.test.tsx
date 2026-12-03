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
    await waitFor(() => expect(router.state.location.pathname).toBe(`/orgs/${ORG_A}`));
  });

  it("signs out with the session CSRF token, clears the session and returns to login", async () => {
    const backend = new FakeBackend({ signedIn: false });
    const { router } = renderApp(backend, "/");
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
    renderApp(backend, "/");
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
    renderApp(backend, "/");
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
    renderApp(new FakeBackend({ signedIn: false }), "/");
    await screen.findByRole("heading", { name: "Sign in to CORE" });
    expect(screen.queryByText(/session ended/i)).not.toBeInTheDocument();
  });
});
