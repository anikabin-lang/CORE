import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useSearchParams } from "react-router";
import { z } from "zod";

import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SelectField, TextAreaField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { can } from "../../lib/permissions";
import { label } from "../../lib/lifecycle";
import { blank, dateTime } from "../common/format";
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

const coordinate = (min: number, max: number, name: string) =>
  z
    .string()
    .refine(
      (v) => v.trim() === "" || (!Number.isNaN(Number(v)) && Number(v) >= min && Number(v) <= max),
      {
        message: `${name} must be a number from ${min} to ${max}`,
      },
    );

const schema = z.object({
  name: z.string().trim().min(1, "Enter a name").max(200, "At most 200 characters"),
  kind: z.enum(["demolition_site", "recovery_facility", "other"]),
  address: z.string().max(1000, "At most 1000 characters"),
  latitude: coordinate(-90, 90, "Latitude"),
  longitude: coordinate(-180, 180, "Longitude"),
});
type Values = z.infer<typeof schema>;

function NewSiteForm({ onDone }: { onDone: () => void }) {
  const { orgId } = useOrg();
  const toast = useToast();
  const create = useCreateSite(orgId);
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
      toast.push("info", `Site “${v.name}” created.`);
      onDone();
    } catch (e) {
      setFormError(
        applyServerError(e, setError, ["name", "kind", "address", "latitude", "longitude"]),
      );
    }
  });

  return (
    <FormCard
      title="New site"
      onSubmit={(e) => void submit(e)}
      submit="Create site"
      busy={create.isPending}
      onCancel={onDone}
    >
      <FormGrid>
        <TextField label="Name" error={err.name?.message} {...register("name")} />
        <SelectField label="Kind" error={err.kind?.message} {...register("kind")}>
          {KINDS.map((k) => (
            <option key={k} value={k}>
              {label(k)}
            </option>
          ))}
        </SelectField>
      </FormGrid>
      <TextAreaField label="Address" error={err.address?.message} {...register("address")} />
      <FormGrid>
        <TextField
          label="Latitude"
          inputMode="decimal"
          error={err.latitude?.message}
          {...register("latitude")}
        />
        <TextField
          label="Longitude"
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
  const [params, setParams] = useSearchParams();
  const kind = KINDS.find((k) => k === params.get("kind"));
  const sites = useSites(orgId, kind);
  const [creating, setCreating] = useState(false);
  const canWrite = can(membership.role, "site.write");

  return (
    <>
      <Breadcrumbs items={[{ label: "Sites" }]} />
      <PageHeader
        title="Sites"
        eyebrow="Records"
        description="Demolition sites where buildings are surveyed, and recovery facilities that receive incoming loads."
        actions={
          canWrite && !creating ? <Button onClick={() => setCreating(true)}>New site</Button> : null
        }
      />
      {creating ? <NewSiteForm onDone={() => setCreating(false)} /> : null}
      <Filters>
        <SelectField
          label="Kind"
          value={kind ?? ""}
          onChange={(e) => setParams(e.target.value ? { kind: e.target.value } : {})}
        >
          <option value="">All kinds</option>
          {KINDS.map((k) => (
            <option key={k} value={k}>
              {label(k)}
            </option>
          ))}
        </SelectField>
      </Filters>
      <PagedTable
        query={sites}
        caption="Sites"
        rowKey={(s) => s.id}
        empty={{
          title: "No sites yet",
          text: canWrite
            ? "Create a demolition site for pre-demolition work or a recovery facility for incoming loads."
            : "Sites created by your team appear here.",
        }}
        columns={[
          {
            header: "Name",
            cell: (s) => <Link to={s.id}>{s.name}</Link>,
          },
          { header: "Kind", cell: (s) => <Badge>{label(s.kind)}</Badge> },
          { header: "Address", cell: (s) => s.address ?? "—" },
          { header: "Created", cell: (s) => dateTime(s.created_at) },
        ]}
      />
    </>
  );
}
