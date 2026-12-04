import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useParams } from "react-router";
import { z } from "zod";

import { Badge, StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { TextAreaField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { label, PROJECT_ACCEPTS_CHILDREN } from "../../lib/lifecycle";
import { can } from "../../lib/permissions";
import { blank, date } from "../common/format";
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
import { useCreateSurvey, useSurveys } from "../surveys/queries";

import { useBuilding, useProject } from "./queries";

const schema = z.object({
  surveyor_name: z.string().max(200, "At most 200 characters"),
  started_on: z.string(),
  summary: z.string().max(4000, "At most 4000 characters"),
});
type Values = z.infer<typeof schema>;

function NewSurveyForm({ buildingId, onDone }: { buildingId: string; onDone: () => void }) {
  const { orgId } = useOrg();
  const toast = useToast();
  const create = useCreateSurvey(orgId, buildingId);
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { surveyor_name: "", started_on: "", summary: "" },
  });
  const err = formState.errors;
  const submit = handleSubmit(async (v) => {
    setFormError(null);
    try {
      await create.mutateAsync({
        surveyor_name: blank(v.surveyor_name),
        started_on: blank(v.started_on),
        summary: blank(v.summary),
      });
      toast.push("info", "Survey created.");
      onDone();
    } catch (e) {
      setFormError(applyServerError(e, setError, ["surveyor_name", "started_on", "summary"]));
    }
  });
  return (
    <FormCard
      title="New survey"
      onSubmit={(e) => void submit(e)}
      submit="Create survey"
      busy={create.isPending}
      onCancel={onDone}
    >
      <FormGrid>
        <TextField
          label="Surveyor"
          error={err.surveyor_name?.message}
          {...register("surveyor_name")}
        />
        <TextField
          label="Started on"
          type="date"
          error={err.started_on?.message}
          {...register("started_on")}
        />
      </FormGrid>
      <TextAreaField label="Summary" error={err.summary?.message} {...register("summary")} />
      <FormError message={formError} />
    </FormCard>
  );
}

export function BuildingDetailPage() {
  const { orgId, membership } = useOrg();
  const { buildingId = "" } = useParams();
  const building = useBuilding(orgId, buildingId);
  const project = useProject(orgId, building.data?.project_id ?? "");
  const surveys = useSurveys(orgId, buildingId);
  const [creating, setCreating] = useState(false);
  const canWrite = can(membership.role, "project.write");
  const projectStatus = project.data?.status;
  const accepts = projectStatus === undefined || PROJECT_ACCEPTS_CHILDREN.includes(projectStatus);

  return (
    <Loaded query={building}>
      {(b) => (
        <>
          <Breadcrumbs
            items={[
              { label: "Projects", to: `/orgs/${orgId}/projects` },
              {
                label: project.data?.name ?? "Project",
                to: `/orgs/${orgId}/projects/${b.project_id}`,
              },
              { label: b.name },
            ]}
          />
          <PageHeader
            title={b.name}
            eyebrow="Building"
            badges={b.use_type ? <Badge>{label(b.use_type)}</Badge> : null}
          />
          <Facts
            rows={[
              ["Address or reference", b.address_or_reference],
              ["Storeys", b.storeys],
              ["Year built", b.year_built],
              ["Gross floor area (m²)", b.gross_floor_area_m2],
              ["Notes", b.notes],
              ["Archived", b.archived_at ? date(b.archived_at.slice(0, 10)) : null],
            ]}
          />
          <Section title="Pre-demolition surveys">
            {canWrite && accepts && !creating ? (
              <Button onClick={() => setCreating(true)}>New survey</Button>
            ) : null}
            {canWrite && !accepts ? (
              <p>A {label(projectStatus ?? "")} project accepts no new surveys.</p>
            ) : null}
            {creating ? (
              <NewSurveyForm buildingId={b.id} onDone={() => setCreating(false)} />
            ) : null}
            <PagedTable
              query={surveys}
              caption="Surveys"
              rowKey={(s) => s.id}
              empty={{
                title: "No surveys yet",
                text: "A survey records the pre-demolition inspections of this building.",
              }}
              columns={[
                {
                  header: "Survey",
                  cell: (s) => (
                    <Link to={`/orgs/${orgId}/surveys/${s.id}`}>
                      {s.started_on ? date(s.started_on) : "Survey"}
                    </Link>
                  ),
                },
                { header: "Surveyor", cell: (s) => s.surveyor_name ?? "—" },
                { header: "Status", cell: (s) => <StatusBadge status={s.status} /> },
              ]}
            />
          </Section>
        </>
      )}
    </Loaded>
  );
}
