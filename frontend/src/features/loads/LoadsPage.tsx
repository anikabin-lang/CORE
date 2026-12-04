import { zodResolver } from "@hookform/resolvers/zod";
import type { InfiniteData, UseInfiniteQueryResult } from "@tanstack/react-query";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { Link, useNavigate, useSearchParams } from "react-router";
import { z } from "zod";

import type { Load } from "../../api/types";
import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SelectField, TextAreaField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { label, LOAD } from "../../lib/lifecycle";
import { can } from "../../lib/permissions";
import { blank, dateTime } from "../common/format";
import {
  applyServerError,
  Breadcrumbs,
  FormCard,
  FormError,
  FormGrid,
  PageHeader,
  PagedTable,
  Section,
} from "../common/ui";
import { useOrg } from "../organizations/OrgContext";
import { useProjectOptions } from "../projects/queries";
import { useSiteOptions } from "../sites/queries";

import { useCreateLoad, useLoads, type LoadStatus, type OriginKind } from "./queries";
import {
  checkWeighbridge,
  toWeighbridgeBody,
  WB_NAMES,
  wbDefaults,
  wbFields,
  WeighbridgeFields,
} from "./weighbridge";

type LoadPages = UseInfiniteQueryResult<
  InfiniteData<{ items: Load[]; next_cursor: string | null }>
>;

export function LoadsTable({ query }: { query: LoadPages }) {
  const { orgId } = useOrg();
  return (
    <PagedTable
      query={query}
      caption="Incoming loads"
      rowKey={(l) => l.id}
      empty={{
        title: "No incoming loads",
        text: "Loads recorded at a recovery facility appear here.",
      }}
      columns={[
        {
          header: "Reference",
          cell: (l) => <Link to={`/orgs/${orgId}/loads/${l.id}`}>{l.reference}</Link>,
        },
        { header: "Received", cell: (l) => dateTime(l.received_at) },
        { header: "Declared origin", cell: (l) => label(l.origin.kind) },
        { header: "Declared material", cell: (l) => l.origin.declared_material ?? "—" },
        { header: "Status", cell: (l) => <StatusBadge status={l.status} /> },
      ]}
    />
  );
}

const ORIGIN_KINDS: OriginKind[] = ["own_project", "external", "unknown"];
const ACTIVITIES = ["demolition", "construction", "renovation", "unknown"] as const;
const text = (max: number) => z.string().max(max, `At most ${max} characters`);

const loadSchema = wbFields
  .extend({
    site_id: z.string().min(1, "Choose the receiving site"),
    reference: z.string().trim().min(1, "Enter a reference").max(100, "At most 100 characters"),
    received_at: z.string(),
    notes: text(4000),
    kind: z.enum(["own_project", "external", "unknown"]),
    project_id: z.string(),
    org_name: text(300),
    site_address: text(1000),
    contact: text(300),
    external_ref: text(200),
    generator_registration_no: text(100),
    transport_document_no: text(100),
    vehicle_registration: text(50),
    haulier: text(300),
    declared_material: text(300),
    declared_source_activity: z.enum(ACTIVITIES),
    declared_by: text(300),
    withWeighbridge: z.boolean(),
  })
  .superRefine((v, ctx) => {
    if (v.kind === "own_project" && v.project_id === "") {
      ctx.addIssue({ code: "custom", path: ["project_id"], message: "Choose the project" });
    }
    if (v.withWeighbridge) checkWeighbridge(v, ctx);
  });
type Values = z.infer<typeof loadSchema>;
const FIELDS = [
  "site_id",
  "reference",
  "received_at",
  "notes",
  "kind",
  "project_id",
  "org_name",
  "site_address",
  "contact",
  "external_ref",
  "generator_registration_no",
  "transport_document_no",
  "vehicle_registration",
  "haulier",
  "declared_material",
  "declared_source_activity",
  "declared_by",
  ...WB_NAMES,
];
const rename = (f: string) => f.replace(/^(origin|weighbridge)\./, "");

function NewLoadForm({ defaultSite, onDone }: { defaultSite: string; onDone: () => void }) {
  const { orgId } = useOrg();
  const toast = useToast();
  const navigate = useNavigate();
  const sites = useSiteOptions(orgId);
  const create = useCreateLoad(orgId);
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, control, formState } = useForm<Values>({
    resolver: zodResolver(loadSchema),
    defaultValues: {
      ...wbDefaults,
      site_id: defaultSite,
      reference: "",
      received_at: "",
      notes: "",
      kind: "unknown",
      project_id: "",
      org_name: "",
      site_address: "",
      contact: "",
      external_ref: "",
      generator_registration_no: "",
      transport_document_no: "",
      vehicle_registration: "",
      haulier: "",
      declared_material: "",
      declared_source_activity: "unknown",
      declared_by: "",
      withWeighbridge: false,
    },
  });
  const kind = useWatch({ control, name: "kind" });
  const withWb = useWatch({ control, name: "withWeighbridge" });
  const wbMode = useWatch({ control, name: "mode" });
  const projects = useProjectOptions(orgId, kind === "own_project");
  const err = formState.errors;

  const submit = handleSubmit(async (v) => {
    setFormError(null);
    try {
      const created = await create.mutateAsync({
        site_id: v.site_id,
        reference: v.reference,
        received_at: v.received_at ? new Date(v.received_at).toISOString() : null,
        notes: blank(v.notes),
        origin: {
          kind: v.kind,
          project_id: v.kind === "own_project" ? v.project_id : null,
          org_name: blank(v.org_name),
          site_address: blank(v.site_address),
          contact: blank(v.contact),
          external_ref: blank(v.external_ref),
          generator_registration_no: blank(v.generator_registration_no),
          transport_document_no: blank(v.transport_document_no),
          vehicle_registration: blank(v.vehicle_registration),
          haulier: blank(v.haulier),
          declared_material: blank(v.declared_material),
          declared_source_activity: v.declared_source_activity,
          declared_by: blank(v.declared_by),
        },
        weighbridge: v.withWeighbridge ? toWeighbridgeBody(v) : null,
      });
      toast.push("info", `Load ${v.reference} recorded.`);
      void navigate(`/orgs/${orgId}/loads/${created.id}`);
    } catch (e) {
      setFormError(applyServerError(e, setError, FIELDS, rename));
    }
  });

  return (
    <FormCard
      title="New incoming load"
      onSubmit={(e) => void submit(e)}
      submit="Record load"
      busy={create.isPending}
      onCancel={onDone}
    >
      <FormGrid>
        <SelectField label="Receiving site" error={err.site_id?.message} {...register("site_id")}>
          <option value="">Choose a site…</option>
          {sites.data?.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} ({label(s.kind)})
            </option>
          ))}
        </SelectField>
        <TextField
          label="Load reference"
          error={err.reference?.message}
          {...register("reference")}
        />
        <TextField
          label="Received at (default: now)"
          type="datetime-local"
          error={err.received_at?.message}
          {...register("received_at")}
        />
      </FormGrid>
      <TextAreaField label="Notes" error={err.notes?.message} {...register("notes")} />

      <fieldset>
        <legend>Declared origin</legend>
        <p>As stated by the sender or the paperwork. It is recorded as declared, not verified.</p>
        <FormGrid>
          <SelectField label="Origin" error={err.kind?.message} {...register("kind")}>
            {ORIGIN_KINDS.map((k) => (
              <option key={k} value={k}>
                {label(k)}
              </option>
            ))}
          </SelectField>
          {kind === "own_project" ? (
            <SelectField
              label="Project"
              error={err.project_id?.message}
              {...register("project_id")}
            >
              <option value="">Choose a project…</option>
              {projects.data?.items.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </SelectField>
          ) : null}
          <TextField
            label="Declared material"
            error={err.declared_material?.message}
            {...register("declared_material")}
          />
          <SelectField
            label="Declared source activity"
            error={err.declared_source_activity?.message}
            {...register("declared_source_activity")}
          >
            {ACTIVITIES.map((a) => (
              <option key={a} value={a}>
                {label(a)}
              </option>
            ))}
          </SelectField>
          <TextField
            label="Declared by"
            error={err.declared_by?.message}
            {...register("declared_by")}
          />
          <TextField label="Organisation" error={err.org_name?.message} {...register("org_name")} />
          <TextField label="Contact" error={err.contact?.message} {...register("contact")} />
          <TextField label="Haulier" error={err.haulier?.message} {...register("haulier")} />
          <TextField
            label="Vehicle registration"
            error={err.vehicle_registration?.message}
            {...register("vehicle_registration")}
          />
          <TextField
            label="Transport document no."
            error={err.transport_document_no?.message}
            {...register("transport_document_no")}
          />
          <TextField
            label="Generator registration no."
            error={err.generator_registration_no?.message}
            {...register("generator_registration_no")}
          />
          <TextField
            label="External reference"
            error={err.external_ref?.message}
            {...register("external_ref")}
          />
        </FormGrid>
        <TextAreaField
          label="Site address"
          error={err.site_address?.message}
          {...register("site_address")}
        />
      </fieldset>

      <fieldset>
        <legend>Weighbridge (measured)</legend>
        <label>
          <input type="checkbox" {...register("withWeighbridge")} /> Record the weighbridge ticket
          now
        </label>
        {withWb ? <WeighbridgeFields register={register} errors={err} mode={wbMode} /> : null}
      </fieldset>
      <FormError message={formError} />
    </FormCard>
  );
}

const STATUSES = Object.keys(LOAD) as LoadStatus[];

export function LoadsPage() {
  const { orgId, membership } = useOrg();
  const [params, setParams] = useSearchParams();
  const status = STATUSES.find((s) => s === params.get("status"));
  const originKind = ORIGIN_KINDS.find((k) => k === params.get("origin_kind"));
  const siteId = params.get("site_id") ?? undefined;
  const loads = useLoads(orgId, {
    ...(status ? { status } : {}),
    ...(originKind ? { originKind } : {}),
    ...(siteId ? { siteId } : {}),
  });
  const [creating, setCreating] = useState(false);
  const canWrite = can(membership.role, "load.write");

  const setFilter = (name: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    setParams(next);
  };

  return (
    <>
      <Breadcrumbs items={[{ label: "Incoming loads" }]} />
      <PageHeader
        title="Incoming loads"
        eyebrow="Post-demolition workflow"
        description="Each load arrives with a declared origin, is weighed at the weighbridge, inspected with photographs and then accepted or rejected."
        actions={
          canWrite && !creating ? <Button onClick={() => setCreating(true)}>New load</Button> : null
        }
      />
      {creating ? (
        <NewLoadForm defaultSite={siteId ?? ""} onDone={() => setCreating(false)} />
      ) : null}
      <Section title="Filter">
        <FormGrid>
          <SelectField
            label="Status"
            value={status ?? ""}
            onChange={(e) => setFilter("status", e.target.value)}
          >
            <option value="">All statuses</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {label(s)}
              </option>
            ))}
          </SelectField>
          <SelectField
            label="Declared origin"
            value={originKind ?? ""}
            onChange={(e) => setFilter("origin_kind", e.target.value)}
          >
            <option value="">Any origin</option>
            {ORIGIN_KINDS.map((k) => (
              <option key={k} value={k}>
                {label(k)}
              </option>
            ))}
          </SelectField>
        </FormGrid>
        {siteId ? (
          <p>
            Showing one site’s loads. <Link to="?">Show all loads</Link>
          </p>
        ) : null}
      </Section>
      <LoadsTable query={loads} />
    </>
  );
}
