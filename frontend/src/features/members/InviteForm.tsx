import { zodResolver } from "@hookform/resolvers/zod";
import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { isApiError } from "../../api/problem";
import { SelectField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { useI18n } from "../../i18n/I18nProvider";
import { blank } from "../common/format";
import { applyServerError, FormCard, FormError, FormGrid } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { ROLES, useCreateInvitation } from "./queries";

function buildSchema(t: ReturnType<typeof useI18n>["t"]) {
  return z.object({
    email: z.string().trim().min(1, t("members.emailRequired")).email(t("members.emailInvalid")),
    role: z.enum(["org_admin", "project_manager", "reviewer", "operator", "viewer"]),
    display_name: z.string().max(200, t("common.maxChars", { max: 200 })),
  });
}
type Values = z.infer<ReturnType<typeof buildSchema>>;

export function InviteForm({ onDone }: { onDone: () => void }) {
  const { orgId } = useOrg();
  const { t, localizeRole, formatDateTime } = useI18n();
  const toast = useToast();
  const create = useCreateInvitation(orgId);
  const schema = useMemo(() => buildSchema(t), [t]);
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
        t("members.inviteEmailedToast", {
          email: invitation.email,
          expires: formatDateTime(invitation.expires_at),
        }),
      );
      onDone();
    } catch (e) {
      if (isApiError(e) && e.code === "email_unavailable") {
        setFormError(t("members.emailUnavailable"));
      } else setFormError(applyServerError(e, setError, ["email", "role", "display_name"]));
    }
  });

  return (
    <FormCard
      title={t("members.inviteButton")}
      onSubmit={(e) => void submit(e)}
      submit={t("members.inviteSubmit")}
      busy={create.isPending}
      onCancel={onDone}
    >
      <FormGrid>
        <TextField
          label={t("members.emailShort")}
          type="email"
          autoComplete="off"
          error={err.email?.message}
          {...register("email")}
        />
        <SelectField label={t("members.roleLabel")} error={err.role?.message} {...register("role")}>
          {ROLES.map((r) => (
            <option key={r} value={r}>
              {localizeRole(r)}
            </option>
          ))}
        </SelectField>
      </FormGrid>
      <TextField
        label={t("members.nameOptionalNewAccount")}
        autoComplete="off"
        error={err.display_name?.message}
        {...register("display_name")}
      />
      <p>{t("members.inviteLinkNote")}</p>
      <FormError message={formError} />
    </FormCard>
  );
}
