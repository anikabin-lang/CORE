import { Link, isRouteErrorResponse, useRouteError } from "react-router";

import { describeError, isApiError } from "../api/problem";

import { StatusScreen } from "./StatusScreen";

/** Route-level error boundary: a thrown error or a missing page, with a way home. */
export function RouteError() {
  const error = useRouteError();
  if (isRouteErrorResponse(error) && error.status === 404) return <NotFound />;
  return (
    <StatusScreen
      code="Error"
      title="Something went wrong"
      actions={
        <>
          <Link to="/">Back to the workspace</Link>
          <a href={window.location.href}>Reload this page</a>
        </>
      }
    >
      <p>
        {isApiError(error) ? describeError(error) : "An unexpected error stopped this page."}{" "}
        Nothing you saved earlier is affected.
      </p>
    </StatusScreen>
  );
}

/** The ``*`` route: no such page (a normal outcome, not a thrown error). */
export function NotFound() {
  return (
    <StatusScreen
      code="404 · Not found"
      title="Page not found"
      actions={
        <>
          <Link to="/">Back to the workspace</Link>
          <Link to="/overview">The CORE story</Link>
        </>
      }
    >
      <p>That page does not exist. It may have moved, or the link may be incomplete.</p>
    </StatusScreen>
  );
}
