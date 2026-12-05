import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { Link, Navigate, useNavigate } from "react-router";
import { z } from "zod";

import { isApiError } from "../../api/problem";
import { BrandMark } from "../../app/BrandMark";
import { StatusScreen } from "../../app/StatusScreen";
import { useOutsideWorkspace } from "../../app/appearance";
import { Button } from "../../components/Button";
import { SelectField } from "../../components/Fields";
import { LoadingState } from "../../components/States";
import { TextField } from "../../components/TextField";
import { Blueprint } from "../../components/cinematic/Blueprint";

import styles from "./LoginPage.module.css";
import { useAuthOptions, useMe, useRegister } from "./queries";

const ORGANIZATION_KINDS = ["recovery_facility", "contractor", "developer", "other"] as const;

const schema = z.object({
  full_name: z
    .string()
    .trim()
    .min(1, "Enter your full name")
    .max(200, "Full name must be 200 characters or fewer"),
  email: z.string().trim().min(1, "Enter your email address").email("Enter a valid email address"),
  password: z
    .string()
    .min(12, "Use at least 12 characters")
    .max(1024, "Password must be 1024 characters or fewer")
    .refine((value) => value.trim().length > 0, "Password cannot be blank"),
  organization_name: z
    .string()
    .trim()
    .min(1, "Enter your organisation name")
    .max(200, "Organisation name must be 200 characters or fewer"),
  organization_kind: z.enum(ORGANIZATION_KINDS),
});
type Values = z.infer<typeof schema>;

export function RegisterPage() {
  useOutsideWorkspace();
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
        <LoadingState label="Checking your session…" />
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
        <LoadingState label="Checking registration availability…" />
      </main>
    );
  }
  if (options.data && !options.data.public_registration_enabled) {
    return (
      <StatusScreen
        code="Registration"
        title="Public registration is disabled"
        actions={
          <>
            <Link to="/login">Sign in</Link>
            <Link to="/">Back to overview</Link>
          </>
        }
      >
        <p>
          Self-registration is turned off for this environment. Sign in with an existing account or
          open an invitation link from your organisation administrator.
        </p>
      </StatusScreen>
    );
  }

  const serverError = registerUser.error
    ? isApiError(registerUser.error) && registerUser.error.status < 500
      ? registerUser.error.message
      : "Registration failed. Try again in a moment."
    : null;

  return (
    <main className={styles.page}>
      <section className={styles.brandPanel} aria-label="About CORE">
        <Link to="/" className={styles.mark} aria-label="CORE overview">
          <BrandMark size={30} />
          CORE
        </Link>
        <Blueprint className={styles.drawing} />
        <div>
          <p className={styles.statement}>
            Create your organisation workspace to record incoming loads, surveys and inspections.
          </p>
          <p>
            <Link to="/overview" className={styles.story}>
              See how it works →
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
          <p className={styles.eyebrow}>Workspace onboarding</p>
          <h1 id="register-heading">Create your CORE account</h1>
          {serverError ? (
            <p role="alert" className={styles.error}>
              {serverError}
            </p>
          ) : null}
          <TextField
            label="Full name"
            type="text"
            autoComplete="name"
            error={formState.errors.full_name?.message}
            {...register("full_name")}
          />
          <TextField
            label="Email"
            type="email"
            autoComplete="email"
            error={formState.errors.email?.message}
            {...register("email")}
          />
          <TextField
            label="Password"
            type="password"
            autoComplete="new-password"
            hint="At least 12 characters."
            error={formState.errors.password?.message}
            {...register("password")}
          />
          <TextField
            label="Organisation name"
            type="text"
            autoComplete="organization"
            error={formState.errors.organization_name?.message}
            {...register("organization_name")}
          />
          <SelectField
            label="Organisation type"
            error={formState.errors.organization_kind?.message}
            {...register("organization_kind")}
          >
            <option value="recovery_facility">Recovery facility</option>
            <option value="contractor">Demolition contractor</option>
            <option value="developer">Construction developer</option>
            <option value="other">Other</option>
          </SelectField>
          <Button type="submit" busy={registerUser.isPending}>
            Create account
          </Button>
          <p className={styles.help}>
            Already have an account? <Link to="/login">Sign in</Link>. Joining an existing
            organisation? Open the invitation link you were sent.
          </p>
        </form>
      </section>
    </main>
  );
}
