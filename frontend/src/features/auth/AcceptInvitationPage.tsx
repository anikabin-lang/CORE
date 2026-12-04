import { zodResolver } from "@hookform/resolvers/zod";
import { useState, type ReactNode } from "react";
import { useForm } from "react-hook-form";
import { Link, useLocation, useNavigate } from "react-router";
import { z } from "zod";

import { describeError, isApiError } from "../../api/problem";
import type { Me } from "../../api/types";
import { Button } from "../../components/Button";
import { LoadingState } from "../../components/States";
import { TextField } from "../../components/TextField";
import { applyServerError, FormError } from "../common/ui";

import styles from "./AcceptInvitationPage.module.css";
import { useAcceptInvitation, useLogout, useMe } from "./queries";
import { useOutsideWorkspace } from "../../app/appearance";

const PASSWORD_MIN = 12;
const PASSWORD_MAX = 1024;

const schema = z
  .object({
    display_name: z.string().max(200, "At most 200 characters"),
    password: z
      .string()
      .min(PASSWORD_MIN, `Use at least ${PASSWORD_MIN} characters`)
      .max(PASSWORD_MAX, `At most ${PASSWORD_MAX} characters`),
    confirm: z.string(),
  })
  .refine((v) => v.password === v.confirm, {
    path: ["confirm"],
    message: "The passwords do not match",
  });
type Values = z.infer<typeof schema>;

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
  return (
    <main className={styles.page}>
      <div className={styles.panel}>
        <p className={styles.eyebrow}>CORE · Invitation</p>
        <h1 className={styles.title}>{title}</h1>
        {children}
      </div>
    </main>
  );
}

function SignInLink() {
  return (
    <Link className={styles.link} to="/login">
      Go to sign in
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
    <Panel title="Join your team on CORE">
      <p className={styles.lead}>
        Choose a password to finish setting up your account. You will be signed in straight away.
      </p>
      <form className={styles.form} onSubmit={(e) => void submit(e)} noValidate>
        <TextField
          label="Your name (optional)"
          autoComplete="name"
          error={err.display_name?.message}
          {...register("display_name")}
        />
        <TextField
          label="Password"
          type="password"
          autoComplete="new-password"
          error={err.password?.message}
          {...register("password")}
        />
        <TextField
          label="Repeat password"
          type="password"
          autoComplete="new-password"
          error={err.confirm?.message}
          {...register("confirm")}
        />
        <p className={styles.hint}>At least {PASSWORD_MIN} characters.</p>
        <FormError message={formError} />
        <Button type="submit" busy={accept.isPending}>
          Accept invitation
        </Button>
      </form>
      <p className={styles.hint}>
        Already have a CORE account? <Link to="/login">Sign in</Link> first, then open the link in
        your e-mail again.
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
    <Panel title="Accept your invitation">
      <p className={styles.lead}>
        You are signed in as <strong>{me.user.display_name}</strong> ({me.user.email}). The
        invitation must be for this address.
      </p>
      {accept.error && !outcomeOf(accept.error) ? (
        <FormError message={describeError(accept.error)} />
      ) : null}
      <div className={styles.actions}>
        <Button busy={accept.isPending} onClick={() => void submit()}>
          Accept invitation
        </Button>
        <Button variant="secondary" busy={logout.isPending} onClick={() => logout.mutate()}>
          Use another account
        </Button>
      </div>
    </Panel>
  );
}

function InvalidInvitation() {
  return (
    <Panel title="This invitation cannot be used">
      <p className={styles.lead} role="alert">
        The link is invalid, has expired, was revoked or has already been used. Ask an administrator
        of the organisation to send you a new invitation.
      </p>
      <SignInLink />
    </Panel>
  );
}

function RequiresSignIn({ signedIn }: { signedIn: boolean }) {
  const logout = useLogout();
  return (
    <Panel title="Sign in to accept">
      <p className={styles.lead} role="alert">
        This address already has a CORE account. Sign in as that account, then open the invitation
        link in your e-mail again.
      </p>
      {signedIn ? (
        <Button busy={logout.isPending} onClick={() => logout.mutate()}>
          Sign out to switch account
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
      <Panel title="Accept your invitation">
        <LoadingState label="Checking your session…" />
      </Panel>
    );
  }
  if (me.data) return <SignedInAccept token={token} me={me.data} onOutcome={setOutcome} />;
  return <NewAccountForm token={token} before={null} onOutcome={setOutcome} />;
}
