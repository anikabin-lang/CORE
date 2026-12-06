import { zodResolver } from "@hookform/resolvers/zod";
import type { InfiniteData, UseInfiniteQueryResult } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useSearchParams } from "react-router";
import { z } from "zod";

import type { Project } from "../../api/types";
import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import buttonStyles from "../../components/Button.module.css";
import { SelectField, TextAreaField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { useI18n } from "../../i18n/I18nProvider";
import { PROJECT } from "../../lib/lifecycle";
import { can } from "../../lib/permissions";
import { blank } from "../common/format";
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
  const { t, formatDate } = useI18n();
  return (
    <PagedTable
      query={query}
      caption={t("projects.title")}
      rowKey={(p) => p.id}
      empty={{ title: t("projects.emptyTitle"), text: t("projects.emptyText") }}
      columns={[
        {
          header: t("projects.projectCol"),
          cell: (p) => <Link to={`/orgs/${orgId}/projects/${p.id}`}>{p.name}</Link>,
        },
        { header: t("projects.referenceLabel"), cell: (p) => p.reference ?? t("common.noneDash") },
        { header: t("projects.statusLabel"), cell: (p) => <StatusBadge status={p.status} /> },
        {
          header: t("projects.startCol"),
          cell: (p) => (p.start_date ? formatDate(p.start_date) : t("common.noneDash")),
        },
      ]}
    />
  );
}

function buildSchema(t: ReturnType<typeof useI18n>["t"]) {
  return z
    .object({
      site_id: z.string().min(1, t("projects.chooseSiteError")),
      name: z
        .string()
        .trim()
        .min(1, t("common.enterName"))
        .max(200, t("common.maxChars", { max: 200 })),
      reference: z.string().max(100, t("common.maxChars", { max: 100 })),
      description: z.string().max(4000, t("common.maxChars", { max: 4000 })),
      start_date: z.string(),
      end_date: z.string(),
    })
    .refine((v) => !v.start_date || !v.end_date || v.end_date >= v.start_date, {
      path: ["end_date"],
      message: t("projects.endBeforeStartError"),
    });
}
type Values = z.infer<ReturnType<typeof buildSchema>>;

function NewProjectForm({ defaultSite, onDone }: { defaultSite: string; onDone: () => void }) {
  const { orgId } = useOrg();
  const { t, localizeSiteKind } = useI18n();
  const toast = useToast();
  const sites = useSiteOptions(orgId);
  const create = useCreateProject(orgId);
  const schema = useMemo(() => buildSchema(t), [t]);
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
      toast.push("info", t("projects.createdToast", { name: v.name }));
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
      title={t("projects.newTitle")}
      onSubmit={(e) => void submit(e)}
      submit={t("projects.createButton")}
      busy={create.isPending}
      onCancel={onDone}
    >
      <SelectField
        label={t("projects.siteLabel")}
        error={err.site_id?.message}
        {...register("site_id")}
      >
        <option value="">{t("common.chooseSiteOption")}</option>
        {sites.data?.map((s) => (
          <option key={s.id} value={s.id}>
            {s.name} ({localizeSiteKind(s.kind)})
          </option>
        ))}
      </SelectField>
      <FormGrid>
        <TextField
          label={t("projects.nameLabel")}
          error={err.name?.message}
          {...register("name")}
        />
        <TextField
          label={t("projects.referenceLabel")}
          error={err.reference?.message}
          {...register("reference")}
        />
        <TextField
          label={t("projects.startDateLabel")}
          type="date"
          error={err.start_date?.message}
          {...register("start_date")}
        />
        <TextField
          label={t("projects.endDateLabel")}
          type="date"
          error={err.end_date?.message}
          {...register("end_date")}
        />
      </FormGrid>
      <TextAreaField
        label={t("projects.descriptionLabel")}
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
  const { t, localizeStatus } = useI18n();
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
      <Breadcrumbs items={[{ label: t("projects.title") }]} />
      <PageHeader
        title={t("projects.title")}
        eyebrow={t("common.recordsEyebrow")}
        description={t("projects.listDescription")}
        actions={
          canWrite && !creating ? (
            <>
              <Link
                to="../start?type=before_demolition"
                className={`${buttonStyles.button} ${buttonStyles.secondary}`}
              >
                {t("projects.guidedStartBtn")}
              </Link>
              <Button onClick={() => setCreating(true)}>{t("projects.newButton")}</Button>
            </>
          ) : null
        }
      />
      {creating ? (
        <NewProjectForm defaultSite={siteId ?? ""} onDone={() => setCreating(false)} />
      ) : null}
      <Filters>
        <SelectField
          label={t("projects.statusLabel")}
          value={status ?? ""}
          onChange={(e) => setFilter("status", e.target.value)}
        >
          <option value="">{t("projects.allStatuses")}</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {localizeStatus(s)}
            </option>
          ))}
        </SelectField>
      </Filters>
      {siteId ? (
        <p>
          {t("projects.oneSiteFilter")} <Link to="?">{t("projects.showAllProjects")}</Link>
        </p>
      ) : null}
      <ProjectsTable query={projects} />
    </>
  );
}
