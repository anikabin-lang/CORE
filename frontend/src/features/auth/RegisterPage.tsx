import { zodResolver } from "@hookform/resolvers/zod";
import { useMemo } from "react";
import { useForm } from "react-hook-form";
import { Link, Navigate, useNavigate } from "react-router";
import { z } from "zod";

import { describeError, isApiError } from "../../api/problem";
import { BrandMark } from "../../app/BrandMark";
import { StatusScreen } from "../../app/StatusScreen";
import { useOutsideWorkspace } from "../../app/appearance";
import { Button } from "../../components/Button";
import { SelectField } from "../../components/Fields";
import { LoadingState } from "../../components/States";
import { TextField } from "../../components/TextField";
import { Blueprint } from "../../components/cinematic/Blueprint";
import { useI18n } from "../../i18n/I18nProvider";
import { LanguageToggle } from "../../i18n/LanguageToggle";

import styles from "./LoginPage.module.css";
import { useAuthOptions, useMe, useRegister } from "./queries";

const ORGANIZATION_KINDS = ["recovery_facility", "contractor", "developer", "other"] as const;

type Values = {
  full_name: string;
  email: string;
  password: string;
  organization_name: string;
  organization_kind: (typeof ORGANIZATION_KINDS)[number];
};

export function RegisterPage() {
  useOutsideWorkspace();
  const { t, localizeOrgKind } = useI18n();
  const schema = useMemo(
    () =>
      z.object({
        full_name: z
          .string()
          .trim()
          .min(1, t("auth.fullNameRequired"))
          .max(200, t("auth.fullNameMax")),
        email: z.string().trim().min(1, t("auth.emailRequired")).email(t("auth.emailInvalid")),
        password: z
          .string()
          .min(12, t("auth.passwordMin"))
          .max(1024, t("auth.passwordMax"))
          .refine((value) => value.trim().length > 0, t("auth.passwordBlank")),
        organization_name: z
          .string()
          .trim()
          .min(1, t("auth.orgNameRequired"))
          .max(200, t("auth.orgNameMax")),
        organization_kind: z.enum(ORGANIZATION_KINDS),
      }),
    [t],
  );
  const me = useMe();
  const options = useAuthOptions();
  const registerUser = useRegister();
  const navigate = useNavigate();
  const { register, handleSubmit, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { organization_kind: "recovery_facility" },
  });

  if (me.isPending) {
    return (
      <main className={styles.formPanel} aria-busy="true">
        <LoadingState label={t("auth.checkingSession")} />
      </main>
    );
  }
  if (me.data) {
    const first = me.data.memberships[0];
    return <Navigate to={first ? `/orgs/${first.organization_id}` : "/dashboard"} replace />;
  }
  if (options.isPending) {
    return (
      <main className={styles.formPanel} aria-busy="true">
        <LoadingState label={t("auth.checkingAvailability")} />
      </main>
    );
  }
  if (options.data && !options.data.public_registration_enabled) {
    return (
      <StatusScreen
        code={t("auth.regDisabledCode")}
        title={t("auth.regDisabledTitle")}
        actions={
          <>
            <Link to="/login">{t("auth.signInLink")}</Link>
            <Link to="/">{t("auth.backToOverview")}</Link>
          </>
        }
      >
        <p>{t("auth.regDisabledBody")}</p>
      </StatusScreen>
    );
  }

  const serverError = registerUser.error
    ? isApiError(registerUser.error) && registerUser.error.status < 500
      ? describeError(registerUser.error)
      : t("auth.registerFailed")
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
          <Link to="/" className={styles.mark} aria-label={t("auth.coreOverviewLink")}>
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
      <section className={styles.formPanel} aria-labelledby="register-heading">
        <form
          className={styles.card}
          aria-busy={registerUser.isPending || undefined}
          onSubmit={(e) =>
            void handleSubmit((values) =>
              registerUser.mutate(values, {
                onSuccess: (session) => {
                  const first = session.memberships[0];
                  void navigate(first ? `/orgs/${first.organization_id}` : "/dashboard", {
                    replace: true,
                  });
                },
              }),
            )(e)
          }
          noValidate
        >
          <p className={styles.eyebrow}>{t("auth.onboardingEyebrow")}</p>
          <h1 id="register-heading">{t("auth.registerHeading")}</h1>
          {serverError ? (
            <p role="alert" className={styles.error}>
              {serverError}
            </p>
          ) : null}
          <TextField
            label={t("auth.fullNameLabel")}
            type="text"
            autoComplete="name"
            error={formState.errors.full_name?.message}
            {...register("full_name")}
          />
          <TextField
            label={t("auth.emailLabel")}
            type="email"
            autoComplete="email"
            error={formState.errors.email?.message}
            {...register("email")}
          />
          <TextField
            label={t("auth.passwordLabel")}
            type="password"
            autoComplete="new-password"
            hint={t("auth.passwordHint")}
            error={formState.errors.password?.message}
            {...register("password")}
          />
          <TextField
            label={t("auth.orgNameLabel")}
            type="text"
            autoComplete="organization"
            error={formState.errors.organization_name?.message}
            {...register("organization_name")}
          />
          <SelectField
            label={t("auth.orgTypeLabel")}
            error={formState.errors.organization_kind?.message}
            {...register("organization_kind")}
          >
            {ORGANIZATION_KINDS.map((kind) => (
              <option key={kind} value={kind}>
                {localizeOrgKind(kind)}
              </option>
            ))}
          </SelectField>
          <Button type="submit" busy={registerUser.isPending}>
            {t("auth.createAccountButton")}
          </Button>
          <p className={styles.help}>
            {t("auth.alreadyAccount")} <Link to="/login">{t("auth.signInLink")}</Link>.{" "}
            {t("auth.joiningExisting")}
          </p>
        </form>
      </section>
    </main>
  );
}
