import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { Link, Navigate, useLocation } from "react-router";
import { z } from "zod";

import { isApiError } from "../../api/problem";
import { Button } from "../../components/Button";
import { LoadingState } from "../../components/States";
import { TextField } from "../../components/TextField";
import { BrandMark } from "../../app/BrandMark";
import { Blueprint } from "../../components/cinematic/Blueprint";

import styles from "./LoginPage.module.css";
import { expiredKey, useAuthOptions, useLogin, useMe } from "./queries";
import { useOutsideWorkspace } from "../../app/appearance";

const schema = z.object({
  email: z.string().min(1, "Enter your email address").email("Enter a valid email address"),
  password: z.string().min(1, "Enter your password"),
});
type Values = z.infer<typeof schema>;

/** Only same-origin paths: never follow a redirect to another site. */
function safeNext(from: unknown): string {
  const path = typeof from === "string" ? from : "";
  return path.startsWith("/") && !path.startsWith("//") && !path.startsWith("/login")
    ? path
    : "/overview";
}

export function LoginPage() {
  useOutsideWorkspace();
  const me = useMe();
  const options = useAuthOptions();
  const location = useLocation();
  const client = useQueryClient();
  const login = useLogin();
  const { register, handleSubmit, formState } = useForm<Values>({ resolver: zodResolver(schema) });
  const expired = client.getQueryData(expiredKey) === true;
  const state = location.state as { from?: { pathname: string; search: string } } | null;
  const next = safeNext(state?.from ? `${state.from.pathname}${state.from.search}` : "/overview");
  const registrationEnabled = options.data?.public_registration_enabled ?? false;

  if (me.isPending) {
    return (
      <main className={styles.formPanel} aria-busy="true">
        <LoadingState label="Checking your session…" />
      </main>
    );
  }
  if (me.data) return <Navigate to={next} replace />;

  const serverError = login.error
    ? isApiError(login.error) && login.error.status < 500
      ? login.error.message
      : "Sign in failed. Try again in a moment."
    : null;

  return (
    <main className={styles.page}>
      <section className={styles.brandPanel} aria-label="About CORE">
        <Link to="/overview" className={styles.mark} aria-label="CORE overview">
          <BrandMark size={30} />
          CORE
        </Link>
        <Blueprint className={styles.drawing} />
        <div>
          <p className={styles.statement}>
            Every building is a stock of materials. CORE records what comes down and where it goes.
          </p>
          <p>
            <Link to="/overview" className={styles.story}>
              See how it works →
            </Link>
          </p>
        </div>
      </section>
      <section className={styles.formPanel} aria-labelledby="login-heading">
        <form
          className={styles.card}
          aria-busy={login.isPending || undefined}
          onSubmit={(e) => void handleSubmit((v) => login.mutate(v))(e)}
          noValidate
        >
          <p className={styles.eyebrow}>Workspace access</p>
          <h1 id="login-heading">Sign in to CORE</h1>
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
          {registrationEnabled ? (
            <p className={styles.help}>
              New organisation? <Link to="/register">Create account</Link>. Joining an existing
              organisation? Open the invitation link you were sent.
            </p>
          ) : (
            <p className={styles.help}>
              New to an organisation? Open the invitation link you were sent.
            </p>
          )}
        </form>
      </section>
    </main>
  );
}
