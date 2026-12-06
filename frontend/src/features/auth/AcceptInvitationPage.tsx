import { zodResolver } from "@hookform/resolvers/zod";
import { useMemo, useState, type ReactNode } from "react";
import { useForm } from "react-hook-form";
import { Link, useLocation, useNavigate } from "react-router";
import { z } from "zod";

import { describeError, isApiError } from "../../api/problem";
import type { Me } from "../../api/types";
import { useOutsideWorkspace } from "../../app/appearance";
import { Button } from "../../components/Button";
import { LoadingState } from "../../components/States";
import { TextField } from "../../components/TextField";
import { useI18n } from "../../i18n/I18nProvider";
import { LanguageToggle } from "../../i18n/LanguageToggle";
import { applyServerError, FormError } from "../common/ui";

import styles from "./AcceptInvitationPage.module.css";
import { useAcceptInvitation, useLogout, useMe } from "./queries";

const PASSWORD_MIN = 12;
const PASSWORD_MAX = 1024;

type Values = { display_name: string; password: string; confirm: string };

/**
 * The e-mailed link is ``/invitations/accept#token=…``: in the fragment, so the token never
 * reaches a server log. ``?token=`` is accepted as well.
 */
export function invitationToken(hash: string, search: string): string | null {
  const fromHash = new URLSearchParams(hash.replace(/^#/, "")).get("token");
  const fromQuery = new URLSearchParams(search).get("token");
  const token = (fromHash ?? fromQuery ?? "").trim();
  return token === "" ? null : token;
}

/** The organisation just joined: the membership the user did not have before. */
function joinedOrgPath(before: Me | null | undefined, after: Me): string {
  const known = new Set(before?.memberships.map((m) => m.membership_id) ?? []);
  const joined = after.memberships.find((m) => !known.has(m.membership_id));
  return joined ? `/orgs/${joined.organization_id}` : "/";
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  const { t } = useI18n();
  return (
    <main className={styles.page}>
      <div className={styles.panel}>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "0.75rem",
          }}
        >
          <p className={styles.eyebrow}>{t("auth.invEyebrow")}</p>
          <LanguageToggle tone="dark" />
        </div>
        <h1 className={styles.title}>{title}</h1>
        {children}
      </div>
    </main>
  );
}

function SignInLink() {
  const { t } = useI18n();
  return (
    <Link className={styles.link} to="/login">
      {t("auth.invGoToSignIn")}
    </Link>
  );
}

type Outcome = "invalid" | "sign_in" | "password";

/** Map the two problems that end the form to a page outcome; ``null`` for anything else. */
function outcomeOf(error: unknown): Outcome | null {
  if (!isApiError(error)) return null;
  if (error.code === "invitation_invalid") return "invalid";
  if (error.code === "invitation_requires_login") return "sign_in";
  return null;
}

function NewAccountForm({
  token,
  before,
  onOutcome,
}: {
  token: string;
  before: Me | null | undefined;
  onOutcome: (outcome: Outcome) => void;
}) {
  const { t } = useI18n();
  const schema = useMemo(
    () =>
      z
        .object({
          display_name: z.string().max(200, t("auth.invMaxChars", { max: 200 })),
          password: z
            .string()
            .min(PASSWORD_MIN, t("auth.invMinPassword", { min: PASSWORD_MIN }))
            .max(PASSWORD_MAX, t("auth.invMaxChars", { max: PASSWORD_MAX })),
          confirm: z.string(),
        })
        .refine((v) => v.password === v.confirm, {
          path: ["confirm"],
          message: t("auth.invPasswordsMismatch"),
        }),
    [t],
  );
  const navigate = useNavigate();
  const accept = useAcceptInvitation();
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { display_name: "", password: "", confirm: "" },
  });
  const err = formState.errors;

  const submit = handleSubmit(async (v) => {
    setFormError(null);
    try {
      const me = await accept.mutateAsync({
        token,
        password: v.password,
        display_name: v.display_name.trim() === "" ? null : v.display_name.trim(),
      });
      void navigate(joinedOrgPath(before, me), { replace: true });
    } catch (e) {
      const outcome = outcomeOf(e);
      if (outcome) onOutcome(outcome);
      else setFormError(applyServerError(e, setError, ["display_name", "password"]));
    }
  });

  return (
    <Panel title={t("auth.invJoinTitle")}>
      <p className={styles.lead}>{t("auth.invJoinLead")}</p>
      <form className={styles.form} onSubmit={(e) => void submit(e)} noValidate>
        <TextField
          label={t("auth.invYourNameOptional")}
          autoComplete="name"
          error={err.display_name?.message}
          {...register("display_name")}
        />
        <TextField
          label={t("auth.passwordLabel")}
          type="password"
          autoComplete="new-password"
          error={err.password?.message}
          {...register("password")}
        />
        <TextField
          label={t("auth.invRepeatPassword")}
          type="password"
          autoComplete="new-password"
          error={err.confirm?.message}
          {...register("confirm")}
        />
        <p className={styles.hint}>{t("auth.passwordHint")}</p>
        <FormError message={formError} />
        <Button type="submit" busy={accept.isPending}>
          {t("auth.invAcceptButton")}
        </Button>
      </form>
      <p className={styles.hint}>
        {t("auth.invAlreadyAccountPrefix")} <Link to="/login">{t("auth.signInLink")}</Link>{" "}
        {t("auth.invAlreadyAccountSuffix")}
      </p>
    </Panel>
  );
}

/** Signed in already: an existing account accepts with the session alone. */
function SignedInAccept({
  token,
  me,
  onOutcome,
}: {
  token: string;
  me: Me;
  onOutcome: (outcome: Outcome) => void;
}) {
  const { t } = useI18n();
  const navigate = useNavigate();
  const accept = useAcceptInvitation();
  const logout = useLogout();

  const submit = async () => {
    try {
      const after = await accept.mutateAsync({ token });
      void navigate(joinedOrgPath(me, after), { replace: true });
    } catch (e) {
      // 422: the invitation is for an address that has no account yet (not this one).
      const outcome = isApiError(e) && e.status === 422 ? "password" : outcomeOf(e);
      if (outcome) onOutcome(outcome);
    }
  };

  return (
    <Panel title={t("auth.invSignedInTitle")}>
      <p className={styles.lead}>
        {t("auth.invSignedInAsPrefix")} <strong>{me.user.display_name}</strong> ({me.user.email}) —{" "}
        {t("auth.invSignedInAddressNote")}
      </p>
      {accept.error && !outcomeOf(accept.error) ? (
        <FormError message={describeError(accept.error)} />
      ) : null}
      <div className={styles.actions}>
        <Button busy={accept.isPending} onClick={() => void submit()}>
          {t("auth.invAcceptButton")}
        </Button>
        <Button variant="secondary" busy={logout.isPending} onClick={() => logout.mutate()}>
          {t("auth.invUseAnotherAccount")}
        </Button>
      </div>
    </Panel>
  );
}

function InvalidInvitation() {
  const { t } = useI18n();
  return (
    <Panel title={t("auth.invInvalidTitle")}>
      <p className={styles.lead} role="alert">
        {t("auth.invInvalidBody")}
      </p>
      <SignInLink />
    </Panel>
  );
}

function RequiresSignIn({ signedIn }: { signedIn: boolean }) {
  const { t } = useI18n();
  const logout = useLogout();
  return (
    <Panel title={t("auth.invNotSignedInTitle")}>
      <p className={styles.lead} role="alert">
        {t("auth.invNotSignedInBody")}
      </p>
      {signedIn ? (
        <Button busy={logout.isPending} onClick={() => logout.mutate()}>
          {t("auth.invSignOutSwitch")}
        </Button>
      ) : (
        <SignInLink />
      )}
    </Panel>
  );
}

/** Public page behind the e-mailed invitation link. */
export function AcceptInvitationPage() {
  useOutsideWorkspace();
  const { t } = useI18n();
  const location = useLocation();
  const me = useMe();
  const token = invitationToken(location.hash, location.search);
  const [outcome, setOutcome] = useState<Outcome | null>(null);

  if (token === null) return <InvalidInvitation />;
  if (outcome === "invalid") return <InvalidInvitation />;
  if (outcome === "sign_in") return <RequiresSignIn signedIn={Boolean(me.data)} />;
  if (outcome === "password") {
    return <NewAccountForm token={token} before={me.data} onOutcome={setOutcome} />;
  }
  if (me.isPending) {
    return (
      <Panel title={t("auth.invSignedInTitle")}>
        <LoadingState label={t("auth.checkingSession")} />
      </Panel>
    );
  }
  if (me.data) return <SignedInAccept token={token} me={me.data} onOutcome={setOutcome} />;
  return <NewAccountForm token={token} before={null} onOutcome={setOutcome} />;
}
