import { zodResolver } from "@hookform/resolvers/zod";
import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useSearchParams } from "react-router";
import { z } from "zod";

import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SelectField, TextAreaField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { useI18n } from "../../i18n/I18nProvider";
import { can } from "../../lib/permissions";
import { blank } from "../common/format";
import {
  applyServerError,
  Breadcrumbs,
  FormCard,
  FormError,
  Filters,
  FormGrid,
  PageHeader,
  PagedTable,
} from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { useCreateSite, useSites, type SiteKind } from "./queries";

const KINDS: SiteKind[] = ["demolition_site", "recovery_facility", "other"];

const coordinate = (min: number, max: number, field: string, t: ReturnType<typeof useI18n>["t"]) =>
  z
    .string()
    .refine(
      (v) => v.trim() === "" || (!Number.isNaN(Number(v)) && Number(v) >= min && Number(v) <= max),
      {
        message: t("sites.coordRangeError", { field, min, max }),
      },
    );

function buildSchema(t: ReturnType<typeof useI18n>["t"]) {
  return z.object({
    name: z
      .string()
      .trim()
      .min(1, t("common.enterName"))
      .max(200, t("common.maxChars", { max: 200 })),
    kind: z.enum(["demolition_site", "recovery_facility", "other"]),
    address: z.string().max(1000, t("common.maxChars", { max: 1000 })),
    latitude: coordinate(-90, 90, t("sites.latitudeLabel"), t),
    longitude: coordinate(-180, 180, t("sites.longitudeLabel"), t),
  });
}
type Values = z.infer<ReturnType<typeof buildSchema>>;

function NewSiteForm({ onDone }: { onDone: () => void }) {
  const { orgId } = useOrg();
  const { t, localizeSiteKind } = useI18n();
  const toast = useToast();
  const create = useCreateSite(orgId);
  const schema = useMemo(() => buildSchema(t), [t]);
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { name: "", kind: "demolition_site", address: "", latitude: "", longitude: "" },
  });
  const err = formState.errors;

  const submit = handleSubmit(async (v) => {
    setFormError(null);
    try {
      await create.mutateAsync({
        name: v.name,
        kind: v.kind,
        address: blank(v.address),
        latitude: blank(v.latitude),
        longitude: blank(v.longitude),
      });
      toast.push("info", t("sites.createdToast", { name: v.name }));
      onDone();
    } catch (e) {
      setFormError(
        applyServerError(e, setError, ["name", "kind", "address", "latitude", "longitude"]),
      );
    }
  });

  return (
    <FormCard
      title={t("sites.newTitle")}
      onSubmit={(e) => void submit(e)}
      submit={t("sites.createButton")}
      busy={create.isPending}
      onCancel={onDone}
    >
      <FormGrid>
        <TextField label={t("sites.nameLabel")} error={err.name?.message} {...register("name")} />
        <SelectField label={t("sites.kindLabel")} error={err.kind?.message} {...register("kind")}>
          {KINDS.map((k) => (
            <option key={k} value={k}>
              {localizeSiteKind(k)}
            </option>
          ))}
        </SelectField>
      </FormGrid>
      <TextAreaField
        label={t("sites.addressLabel")}
        error={err.address?.message}
        {...register("address")}
      />
      <FormGrid>
        <TextField
          label={t("sites.latitudeLabel")}
          inputMode="decimal"
          error={err.latitude?.message}
          {...register("latitude")}
        />
        <TextField
          label={t("sites.longitudeLabel")}
          inputMode="decimal"
          error={err.longitude?.message}
          {...register("longitude")}
        />
      </FormGrid>
      <FormError message={formError} />
    </FormCard>
  );
}

export function SitesPage() {
  const { orgId, membership } = useOrg();
  const { t, localizeSiteKind, formatDateTime } = useI18n();
  const [params, setParams] = useSearchParams();
  const kind = KINDS.find((k) => k === params.get("kind"));
  const sites = useSites(orgId, kind);
  const [creating, setCreating] = useState(false);
  const canWrite = can(membership.role, "site.write");

  return (
    <>
      <Breadcrumbs items={[{ label: t("sites.title") }]} />
      <PageHeader
        title={t("sites.title")}
        eyebrow={t("common.recordsEyebrow")}
        description={t("sites.listDescription")}
        actions={
          canWrite && !creating ? (
            <Button onClick={() => setCreating(true)}>{t("sites.newButton")}</Button>
          ) : null
        }
      />
      {creating ? <NewSiteForm onDone={() => setCreating(false)} /> : null}
      <Filters>
        <SelectField
          label={t("sites.kindLabel")}
          value={kind ?? ""}
          onChange={(e) => setParams(e.target.value ? { kind: e.target.value } : {})}
        >
          <option value="">{t("sites.allKinds")}</option>
          {KINDS.map((k) => (
            <option key={k} value={k}>
              {localizeSiteKind(k)}
            </option>
          ))}
        </SelectField>
      </Filters>
      <PagedTable
        query={sites}
        caption={t("sites.title")}
        rowKey={(s) => s.id}
        empty={{
          title: t("sites.emptyTitleYet"),
          text: canWrite ? t("sites.emptyTextWrite") : t("sites.emptyTextRead"),
        }}
        columns={[
          {
            header: t("sites.nameLabel"),
            cell: (s) => <Link to={s.id}>{s.name}</Link>,
          },
          { header: t("sites.kindLabel"), cell: (s) => <Badge>{localizeSiteKind(s.kind)}</Badge> },
          { header: t("sites.addressLabel"), cell: (s) => s.address ?? t("common.noneDash") },
          { header: t("sites.createdLabel"), cell: (s) => formatDateTime(s.created_at) },
        ]}
      />
    </>
  );
}
