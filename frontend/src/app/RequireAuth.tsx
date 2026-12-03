import { Navigate, Outlet, useLocation } from "react-router";

import { ErrorState, LoadingState } from "../components/States";
import { useMe } from "../features/auth/queries";

/** Everything below needs a session. The server decides; this only follows its answer. */
export function RequireAuth() {
  const me = useMe();
  const location = useLocation();
  if (me.isPending) return <LoadingState label="Checking your session…" />;
  if (me.isError) return <ErrorState error={me.error} onRetry={() => void me.refetch()} />;
  if (me.data === null) return <Navigate to="/login" replace state={{ from: location }} />;
  return <Outlet />;
}
