import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { isApiError } from "../../api/problem";
import { SelectField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { blank, dateTime } from "../common/format";
import { applyServerError, FormCard, FormError, FormGrid } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { ROLES, useCreateInvitation } from "./queries";
import { roleLabel } from "./roles";

const schema = z.object({
  email: z.string().trim().min(1, "Enter an email address").email("Enter a valid email address"),
  role: z.enum(["org_admin", "project_manager", "reviewer", "operator", "viewer"]),
  display_name: z.string().max(200, "At most 200 characters"),
});
type Values = z.infer<typeof schema>;

const EMAIL_UNAVAILABLE =
  "The invitation was created, but this server cannot send e-mail, so nobody was notified. " +
  "The link is only ever sent by e-mail and cannot be shown here. Revoke the invitation below " +
  "and invite again once e-mail delivery is configured.";

export function InviteForm({ onDone }: { onDone: () => void }) {
  const { orgId } = useOrg();
  const toast = useToast();
  const create = useCreateInvitation(orgId);
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { email: "", role: "viewer", display_name: "" },
  });
  const err = formState.errors;

  const submit = handleSubmit(async (v) => {
    setFormError(null);
    try {
      const invitation = await create.mutateAsync({
        email: v.email.trim(),
        role: v.role,
        display_name: blank(v.display_name),
      });
      toast.push(
        "info",
        `Invitation e-mailed to ${invitation.email}. It works once, until ${dateTime(invitation.expires_at)}.`,
      );
      onDone();
    } catch (e) {
      if (isApiError(e) && e.code === "email_unavailable") setFormError(EMAIL_UNAVAILABLE);
      else setFormError(applyServerError(e, setError, ["email", "role", "display_name"]));
    }
  });

  return (
    <FormCard
      title="Invite someone"
      onSubmit={(e) => void submit(e)}
      submit="Send invitation"
      busy={create.isPending}
      onCancel={onDone}
    >
      <FormGrid>
        <TextField
          label="Email"
          type="email"
          autoComplete="off"
          error={err.email?.message}
          {...register("email")}
        />
        <SelectField label="Role" error={err.role?.message} {...register("role")}>
          {ROLES.map((r) => (
            <option key={r} value={r}>
              {roleLabel(r)}
            </option>
          ))}
        </SelectField>
      </FormGrid>
      <TextField
        label="Name (optional, new accounts only)"
        autoComplete="off"
        error={err.display_name?.message}
        {...register("display_name")}
      />
      <p>
        The invitation link is e-mailed to this address and works once. It is never shown here. A
        person who already has a CORE account signs in first, then opens the link.
      </p>
      <FormError message={formError} />
    </FormCard>
  );
}
