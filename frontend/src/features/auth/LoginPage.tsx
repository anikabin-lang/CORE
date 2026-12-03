import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { Navigate, useLocation } from "react-router";
import { z } from "zod";

import { isApiError } from "../../api/problem";
import { Button } from "../../components/Button";
import { LoadingState } from "../../components/States";
import { TextField } from "../../components/TextField";

import { expiredKey, useLogin, useMe } from "./queries";
import styles from "./LoginPage.module.css";

const schema = z.object({
  email: z.string().min(1, "Enter your email address").email("Enter a valid email address"),
  password: z.string().min(1, "Enter your password"),
});
type Values = z.infer<typeof schema>;

/** Only same-origin paths: never follow a redirect to another site. */
function safeNext(from: unknown): string {
  const path = typeof from === "string" ? from : "";
  return path.startsWith("/") && !path.startsWith("//") && !path.startsWith("/login") ? path : "/";
}

export function LoginPage() {
  const me = useMe();
  const location = useLocation();
  const client = useQueryClient();
  const login = useLogin();
  const { register, handleSubmit, formState } = useForm<Values>({ resolver: zodResolver(schema) });
  const expired = client.getQueryData(expiredKey) === true;
  const state = location.state as { from?: { pathname: string; search: string } } | null;
  const next = safeNext(state?.from ? `${state.from.pathname}${state.from.search}` : "/");

  if (me.isPending) return <LoadingState label="Checking your session…" />;
  if (me.data) return <Navigate to={next} replace />;

  const serverError = login.error
    ? isApiError(login.error) && login.error.status < 500
      ? login.error.message
      : "Sign in failed. Try again in a moment."
    : null;

  return (
    <main className={styles.page}>
      <form
        className={styles.card}
        onSubmit={(e) => void handleSubmit((v) => login.mutate(v))(e)}
        noValidate
      >
        <h1>Sign in to CORE</h1>
        {expired ? (
          <p role="status" className={styles.notice}>
            Your session ended. Sign in again to continue.
          </p>
        ) : null}
        {serverError ? (
          <p role="alert" className={styles.error}>
            {serverError}
          </p>
        ) : null}
        <TextField
          label="Email"
          type="email"
          autoComplete="username"
          error={formState.errors.email?.message}
          {...register("email")}
        />
        <TextField
          label="Password"
          type="password"
          autoComplete="current-password"
          error={formState.errors.password?.message}
          {...register("password")}
        />
        <Button type="submit" busy={login.isPending}>
          Sign in
        </Button>
      </form>
    </main>
  );
}
