import { Link, isRouteErrorResponse, useRouteError } from "react-router";

import { describeError, isApiError } from "../api/problem";
import { EmptyState } from "../components/States";

/** Route-level error boundary: a thrown error or a missing page, with a way home. */
export function RouteError() {
  const error = useRouteError();
  const missing = isRouteErrorResponse(error) && error.status === 404;
  return (
    <main style={{ padding: "2rem", maxWidth: "40rem", margin: "0 auto" }}>
      {missing ? (
        <EmptyState title="Page not found">That page does not exist.</EmptyState>
      ) : (
        <EmptyState title="Something went wrong">
          {isApiError(error) ? describeError(error) : "An unexpected error stopped this page."}
        </EmptyState>
      )}
      <p style={{ textAlign: "center" }}>
        <Link to="/">Back to the start</Link>
      </p>
    </main>
  );
}

/** The ``*`` route: no such page (a normal outcome, not a thrown error). */
export function NotFound() {
  return (
    <main style={{ padding: "2rem", maxWidth: "40rem", margin: "0 auto" }}>
      <EmptyState title="Page not found">That page does not exist.</EmptyState>
      <p style={{ textAlign: "center" }}>
        <Link to="/">Back to the start</Link>
      </p>
    </main>
  );
}
