import { useEffect, useRef } from "react";
import { Navigate, useNavigate } from "react-router";

import { useOutsideWorkspace } from "../../app/appearance";
import { LoadingState } from "../../components/States";

import { useLogout, useMe } from "./queries";

export function LogoutPage() {
  useOutsideWorkspace();
  const me = useMe();
  const logout = useLogout();
  const navigate = useNavigate();
  const started = useRef(false);

  useEffect(() => {
    if (me.isPending || me.data === null || started.current) return;
    started.current = true;
    logout.mutate(undefined, {
      onSettled: () => void navigate("/login", { replace: true }),
    });
  }, [logout, me.data, me.isPending, navigate]);

  if (!me.isPending && me.data === null) {
    return <Navigate to="/login" replace />;
  }
  return (
    <main aria-busy="true">
      <LoadingState label="Signing out…" />
    </main>
  );
}
