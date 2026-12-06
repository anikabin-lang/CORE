import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";
import { useForm } from "react-hook-form";
import { Link, Navigate, useLocation } from "react-router";
import { z } from "zod";

import { describeError, isApiError } from "../../api/problem";
import { BrandMark } from "../../app/BrandMark";
import { useOutsideWorkspace } from "../../app/appearance";
import { Button } from "../../components/Button";
import { LoadingState } from "../../components/States";
import { TextField } from "../../components/TextField";
import { Blueprint } from "../../components/cinematic/Blueprint";
import { useI18n } from "../../i18n/I18nProvider";
import { LanguageToggle } from "../../i18n/LanguageToggle";

import styles from "./LoginPage.module.css";
import { expiredKey, useAuthOptions, useLogin, useMe } from "./queries";

type Values = { email: string; password: string };

/** Only same-origin paths: never follow a redirect to another site. */
function safeNext(from: unknown): string {
  const path = typeof from === "string" ? from : "";
  return path.startsWith("/") && !path.startsWith("//") && !path.startsWith("/login")
    ? path
    : "/overview";
}

export function LoginPage() {
  useOutsideWorkspace();
  const { t } = useI18n();
  const schema = useMemo(
    () =>
      z.object({
        email: z.string().min(1, t("auth.emailRequired")).email(t("auth.emailInvalid")),
        password: z.string().min(1, t("auth.passwordRequired")),
      }),
    [t],
  );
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
        <LoadingState label={t("auth.checkingSession")} />
      </main>
    );
  }
  if (me.data) return <Navigate to={next} replace />;

  const serverError = login.error
    ? isApiError(login.error) && login.error.status < 500
      ? describeError(login.error)
      : t("auth.signInFailed")
    : null;

  return (
    <main className={styles.page}>
      <section className={styles.brandPanel} aria-label={t("auth.aboutCore")}>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "0.75rem",
          }}
        >
          <Link to="/overview" className={styles.mark} aria-label={t("auth.coreOverviewLink")}>
            <BrandMark size={30} />
            CORE
          </Link>
          <LanguageToggle tone="dark" />
        </div>
        <Blueprint className={styles.drawing} />
        <div>
          <p className={styles.statement}>{t("auth.loginStatement")}</p>
          <p>
            <Link to="/overview" className={styles.story}>
              {t("auth.seeHowItWorks")}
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
          <p className={styles.eyebrow}>{t("auth.workspaceAccess")}</p>
          <h1 id="login-heading">{t("auth.signInHeading")}</h1>
          {expired ? (
            <p role="status" className={styles.notice}>
              {t("auth.sessionEndedNotice")}
            </p>
          ) : null}
          {serverError ? (
            <p role="alert" className={styles.error}>
              {serverError}
            </p>
          ) : null}
          <TextField
            label={t("auth.emailLabel")}
            type="email"
            autoComplete="username"
            error={formState.errors.email?.message}
            {...register("email")}
          />
          <TextField
            label={t("auth.passwordLabel")}
            type="password"
            autoComplete="current-password"
            error={formState.errors.password?.message}
            {...register("password")}
          />
          <Button type="submit" busy={login.isPending}>
            {t("auth.signInButton")}
          </Button>
          {registrationEnabled ? (
            <p className={styles.help}>
              {t("auth.newOrgLead")} <Link to="/register">{t("auth.createAccountLink")}</Link>.{" "}
              {t("auth.joiningExistingShort")}
            </p>
          ) : (
            <p className={styles.help}>{t("auth.newToOrgHint")}</p>
          )}
        </form>
      </section>
    </main>
  );
}
