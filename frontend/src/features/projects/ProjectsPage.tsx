import { zodResolver } from "@hookform/resolvers/zod";
import type { InfiniteData, UseInfiniteQueryResult } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useSearchParams } from "react-router";
import { z } from "zod";

import type { Project } from "../../api/types";
import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SelectField, TextAreaField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { label, PROJECT } from "../../lib/lifecycle";
import { can } from "../../lib/permissions";
import { blank, date } from "../common/format";
import {
  applyServerError,
  Filters,
  Breadcrumbs,
  FormCard,
  FormError,
  FormGrid,
  PageHeader,
  PagedTable,
} from "../common/ui";
import { useOrg } from "../organizations/OrgContext";
import { useSiteOptions } from "../sites/queries";

import { useCreateProject, useProjects, type ProjectStatus } from "./queries";

type ProjectPages = UseInfiniteQueryResult<
  InfiniteData<{ items: Project[]; next_cursor: string | null }>
>;

export function ProjectsTable({ query }: { query: ProjectPages }) {
  const { orgId } = useOrg();
  return (
    <PagedTable
      query={query}
      caption="Projects"
      rowKey={(p) => p.id}
      empty={{ title: "No projects", text: "Projects appear here once they are created." }}
      columns={[
        {
          header: "Project",
          cell: (p) => <Link to={`/orgs/${orgId}/projects/${p.id}`}>{p.name}</Link>,
        },
        { header: "Reference", cell: (p) => p.reference ?? "—" },
        { header: "Status", cell: (p) => <StatusBadge status={p.status} /> },
        { header: "Start", cell: (p) => (p.start_date ? date(p.start_date) : "—") },
      ]}
    />
  );
}

const schema = z
  .object({
    site_id: z.string().min(1, "Choose a site"),
    name: z.string().trim().min(1, "Enter a name").max(200, "At most 200 characters"),
    reference: z.string().max(100, "At most 100 characters"),
    description: z.string().max(4000, "At most 4000 characters"),
    start_date: z.string(),
    end_date: z.string(),
  })
  .refine((v) => !v.start_date || !v.end_date || v.end_date >= v.start_date, {
    path: ["end_date"],
    message: "The end date cannot be before the start date",
  });
type Values = z.infer<typeof schema>;

function NewProjectForm({ defaultSite, onDone }: { defaultSite: string; onDone: () => void }) {
  const { orgId } = useOrg();
  const toast = useToast();
  const sites = useSiteOptions(orgId);
  const create = useCreateProject(orgId);
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      site_id: defaultSite,
      name: "",
      reference: "",
      description: "",
      start_date: "",
      end_date: "",
    },
  });
  const err = formState.errors;

  const submit = handleSubmit(async (v) => {
    setFormError(null);
    try {
      await create.mutateAsync({
        site_id: v.site_id,
        name: v.name,
        reference: blank(v.reference),
        description: blank(v.description),
        start_date: blank(v.start_date),
        end_date: blank(v.end_date),
      });
      toast.push("info", `Project “${v.name}” created.`);
      onDone();
    } catch (e) {
      setFormError(
        applyServerError(e, setError, [
          "site_id",
          "name",
          "reference",
          "description",
          "start_date",
          "end_date",
        ]),
      );
    }
  });

  return (
    <FormCard
      title="New project"
      onSubmit={(e) => void submit(e)}
      submit="Create project"
      busy={create.isPending}
      onCancel={onDone}
    >
      <SelectField label="Site" error={err.site_id?.message} {...register("site_id")}>
        <option value="">Choose a site…</option>
        {sites.data?.map((s) => (
          <option key={s.id} value={s.id}>
            {s.name} ({label(s.kind)})
          </option>
        ))}
      </SelectField>
      <FormGrid>
        <TextField label="Name" error={err.name?.message} {...register("name")} />
        <TextField label="Reference" error={err.reference?.message} {...register("reference")} />
        <TextField
          label="Start date"
          type="date"
          error={err.start_date?.message}
          {...register("start_date")}
        />
        <TextField
          label="End date"
          type="date"
          error={err.end_date?.message}
          {...register("end_date")}
        />
      </FormGrid>
      <TextAreaField
        label="Description"
        error={err.description?.message}
        {...register("description")}
      />
      <FormError message={formError} />
    </FormCard>
  );
}

const STATUSES = Object.keys(PROJECT) as ProjectStatus[];

export function ProjectsPage() {
  const { orgId, membership } = useOrg();
  const [params, setParams] = useSearchParams();
  const status = STATUSES.find((s) => s === params.get("status"));
  const siteId = params.get("site_id") ?? undefined;
  const projects = useProjects(orgId, {
    ...(status ? { status } : {}),
    ...(siteId ? { siteId } : {}),
  });
  const [creating, setCreating] = useState(false);
  const canWrite = can(membership.role, "project.write");

  const setFilter = (name: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    setParams(next);
  };

  return (
    <>
      <Breadcrumbs items={[{ label: "Projects" }]} />
      <PageHeader
        title="Projects"
        eyebrow="Records"
        description="A project groups the buildings on a site. Pre-demolition surveys and their component inventory belong to each building."
        actions={
          canWrite && !creating ? (
            <Button onClick={() => setCreating(true)}>New project</Button>
          ) : null
        }
      />
      {creating ? (
        <NewProjectForm defaultSite={siteId ?? ""} onDone={() => setCreating(false)} />
      ) : null}
      <Filters>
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
      </Filters>
      {siteId ? (
        <p>
          Showing one site’s projects. <Link to="?">Show all projects</Link>
        </p>
      ) : null}
      <ProjectsTable query={projects} />
    </>
  );
}
