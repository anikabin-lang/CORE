import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useParams } from "react-router";
import { z } from "zod";

import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SelectField, TextAreaField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { label, nextStates, PROJECT, PROJECT_ACCEPTS_CHILDREN } from "../../lib/lifecycle";
import { can } from "../../lib/permissions";
import { blank, date, dateTime } from "../common/format";
import { StatusActions } from "../common/StatusActions";
import {
  applyServerError,
  Breadcrumbs,
  Facts,
  FormCard,
  FormError,
  FormGrid,
  Loaded,
  PageHeader,
  PagedTable,
  Section,
} from "../common/ui";
import { useOrg } from "../organizations/OrgContext";
import { useSite } from "../sites/queries";

import {
  useBuildings,
  useCreateBuilding,
  useProject,
  useSetProjectStatus,
  type ProjectStatus,
} from "./queries";

const USES = [
  "residential",
  "commercial",
  "industrial",
  "institutional",
  "mixed",
  "other",
] as const;

const optionalInt = (min: number, max: number, name: string) =>
  z
    .string()
    .refine(
      (v) => v.trim() === "" || (/^\d+$/.test(v.trim()) && Number(v) >= min && Number(v) <= max),
      {
        message: `${name} must be a whole number from ${min} to ${max}`,
      },
    );

const schema = z.object({
  name: z.string().trim().min(1, "Enter a name").max(200, "At most 200 characters"),
  address_or_reference: z.string().max(1000, "At most 1000 characters"),
  use_type: z.string(),
  storeys: optionalInt(0, 300, "Storeys"),
  year_built: optionalInt(1000, 2100, "Year built"),
  gross_floor_area_m2: z
    .string()
    .refine((v) => v.trim() === "" || (!Number.isNaN(Number(v)) && Number(v) > 0), {
      message: "Floor area must be a number above 0",
    }),
  notes: z.string().max(4000, "At most 4000 characters"),
});
type Values = z.infer<typeof schema>;
const FIELDS = [
  "name",
  "address_or_reference",
  "use_type",
  "storeys",
  "year_built",
  "gross_floor_area_m2",
  "notes",
];

function NewBuildingForm({ projectId, onDone }: { projectId: string; onDone: () => void }) {
  const { orgId } = useOrg();
  const toast = useToast();
  const create = useCreateBuilding(orgId, projectId);
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: "",
      address_or_reference: "",
      use_type: "",
      storeys: "",
      year_built: "",
      gross_floor_area_m2: "",
      notes: "",
    },
  });
  const err = formState.errors;

  const submit = handleSubmit(async (v) => {
    setFormError(null);
    const use = USES.find((u) => u === v.use_type);
    try {
      await create.mutateAsync({
        name: v.name,
        address_or_reference: blank(v.address_or_reference),
        use_type: use ?? null,
        storeys: v.storeys.trim() === "" ? null : Number(v.storeys),
        year_built: v.year_built.trim() === "" ? null : Number(v.year_built),
        gross_floor_area_m2: blank(v.gross_floor_area_m2),
        notes: blank(v.notes),
      });
      toast.push("info", `Building “${v.name}” created.`);
      onDone();
    } catch (e) {
      setFormError(applyServerError(e, setError, FIELDS));
    }
  });

  return (
    <FormCard
      title="New building"
      onSubmit={(e) => void submit(e)}
      submit="Create building"
      busy={create.isPending}
      onCancel={onDone}
    >
      <FormGrid>
        <TextField label="Name" error={err.name?.message} {...register("name")} />
        <SelectField label="Use" error={err.use_type?.message} {...register("use_type")}>
          <option value="">Not stated</option>
          {USES.map((u) => (
            <option key={u} value={u}>
              {label(u)}
            </option>
          ))}
        </SelectField>
        <TextField
          label="Storeys"
          inputMode="numeric"
          error={err.storeys?.message}
          {...register("storeys")}
        />
        <TextField
          label="Year built"
          inputMode="numeric"
          error={err.year_built?.message}
          {...register("year_built")}
        />
        <TextField
          label="Gross floor area (m²)"
          inputMode="decimal"
          error={err.gross_floor_area_m2?.message}
          {...register("gross_floor_area_m2")}
        />
      </FormGrid>
      <TextField
        label="Address or reference"
        error={err.address_or_reference?.message}
        {...register("address_or_reference")}
      />
      <TextAreaField label="Notes" error={err.notes?.message} {...register("notes")} />
      <FormError message={formError} />
    </FormCard>
  );
}

export function ProjectDetailPage() {
  const { orgId, membership } = useOrg();
  const { projectId = "" } = useParams();
  const project = useProject(orgId, projectId);
  const site = useSite(orgId, project.data?.site_id ?? "");
  const buildings = useBuildings(orgId, projectId);
  const setStatus = useSetProjectStatus(orgId, projectId);
  const [creating, setCreating] = useState(false);
  const canWrite = can(membership.role, "project.write");

  return (
    <Loaded query={project}>
      {(p) => (
        <>
          <Breadcrumbs
            items={[{ label: "Projects", to: `/orgs/${orgId}/projects` }, { label: p.name }]}
          />
          <PageHeader title={p.name} eyebrow="Project" badges={<StatusBadge status={p.status} />} />
          <Facts
            rows={[
              [
                "Site",
                <Link key="s" to={`/orgs/${orgId}/sites/${p.site_id}`}>
                  {site.data?.name ?? "Site"}
                </Link>,
              ],
              ["Reference", p.reference],
              ["Start", p.start_date ? date(p.start_date) : null],
              ["End", p.end_date ? date(p.end_date) : null],
              ["Description", p.description],
              ["Updated", dateTime(p.updated_at)],
            ]}
          />
          {canWrite ? (
            <Section title="Status">
              <StatusActions
                states={nextStates(PROJECT, p.status)}
                onMove={(s) => setStatus.mutate(s as ProjectStatus)}
                busy={setStatus.isPending}
                error={setStatus.error}
              />
              {nextStates(PROJECT, p.status).length === 0 ? (
                <p>No further status changes are possible.</p>
              ) : null}
            </Section>
          ) : null}
          <Section title="Buildings" note="Surveys are opened from a building.">
            {canWrite && PROJECT_ACCEPTS_CHILDREN.includes(p.status) && !creating ? (
              <Button onClick={() => setCreating(true)}>New building</Button>
            ) : null}
            {canWrite && !PROJECT_ACCEPTS_CHILDREN.includes(p.status) ? (
              <p>A {label(p.status)} project accepts no new buildings.</p>
            ) : null}
            {creating ? (
              <NewBuildingForm projectId={p.id} onDone={() => setCreating(false)} />
            ) : null}
            <PagedTable
              query={buildings}
              caption="Buildings"
              rowKey={(b) => b.id}
              empty={{
                title: "No buildings yet",
                text: "Add the buildings that will be surveyed.",
              }}
              columns={[
                {
                  header: "Building",
                  cell: (b) => <Link to={`/orgs/${orgId}/buildings/${b.id}`}>{b.name}</Link>,
                },
                { header: "Use", cell: (b) => (b.use_type ? label(b.use_type) : "—") },
                { header: "Storeys", cell: (b) => b.storeys ?? "—" },
                { header: "Year built", cell: (b) => b.year_built ?? "—" },
              ]}
            />
          </Section>
        </>
      )}
    </Loaded>
  );
}
