import { zodResolver } from "@hookform/resolvers/zod";
import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useParams } from "react-router";
import { z } from "zod";

import { Badge, StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { TextAreaField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { useI18n } from "../../i18n/I18nProvider";
import { PROJECT_ACCEPTS_CHILDREN } from "../../lib/lifecycle";
import { can } from "../../lib/permissions";
import { blank } from "../common/format";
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

const KNOWN_USES = [
  "residential",
  "commercial",
  "industrial",
  "institutional",
  "mixed",
  "other",
] as const;

function buildSchema(t: ReturnType<typeof useI18n>["t"]) {
  return z.object({
    surveyor_name: z.string().max(200, t("common.maxChars", { max: 200 })),
    started_on: z.string(),
    summary: z.string().max(4000, t("common.maxChars", { max: 4000 })),
  });
}
type Values = z.infer<ReturnType<typeof buildSchema>>;

function NewSurveyForm({ buildingId, onDone }: { buildingId: string; onDone: () => void }) {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const toast = useToast();
  const create = useCreateSurvey(orgId, buildingId);
  const schema = useMemo(() => buildSchema(t), [t]);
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
      toast.push("info", t("projects.surveyCreatedToast"));
      onDone();
    } catch (e) {
      setFormError(applyServerError(e, setError, ["surveyor_name", "started_on", "summary"]));
    }
  });
  return (
    <FormCard
      title={t("projects.newSurveyTitle")}
      onSubmit={(e) => void submit(e)}
      submit={t("projects.createSurveyButton")}
      busy={create.isPending}
      onCancel={onDone}
    >
      <FormGrid>
        <TextField
          label={t("projects.surveyorLabel")}
          error={err.surveyor_name?.message}
          {...register("surveyor_name")}
        />
        <TextField
          label={t("projects.startedOnLabel")}
          type="date"
          error={err.started_on?.message}
          {...register("started_on")}
        />
      </FormGrid>
      <TextAreaField
        label={t("projects.summaryLabel")}
        error={err.summary?.message}
        {...register("summary")}
      />
      <FormError message={formError} />
    </FormCard>
  );
}

export function BuildingDetailPage() {
  const { orgId, membership } = useOrg();
  const { t, localizeStatus, formatDate } = useI18n();
  const { buildingId = "" } = useParams();
  const building = useBuilding(orgId, buildingId);
  const project = useProject(orgId, building.data?.project_id ?? "");
  const surveys = useSurveys(orgId, buildingId);
  const [creating, setCreating] = useState(false);
  const canWrite = can(membership.role, "project.write");
  const projectStatus = project.data?.status;
  const accepts = projectStatus === undefined || PROJECT_ACCEPTS_CHILDREN.includes(projectStatus);
  const buildingUseLabel = (useType: string) =>
    (KNOWN_USES as readonly string[]).includes(useType)
      ? t(`projects.buildingUses.${useType as (typeof KNOWN_USES)[number]}`)
      : useType;

  return (
    <Loaded query={building}>
      {(b) => (
        <>
          <Breadcrumbs
            items={[
              { label: t("projects.title"), to: `/orgs/${orgId}/projects` },
              {
                label: project.data?.name ?? t("projects.projectCol"),
                to: `/orgs/${orgId}/projects/${b.project_id}`,
              },
              { label: b.name },
            ]}
          />
          <PageHeader
            title={b.name}
            eyebrow={t("projects.buildingEyebrow")}
            badges={b.use_type ? <Badge>{buildingUseLabel(b.use_type)}</Badge> : null}
          />
          <Facts
            rows={[
              [t("projects.addressOrRefLabel"), b.address_or_reference],
              [t("projects.storeysLabel"), b.storeys],
              [t("projects.yearBuiltLabel"), b.year_built],
              [t("projects.gfaLabel"), b.gross_floor_area_m2],
              [t("projects.notesLabel"), b.notes],
              [
                t("projects.buildingArchivedLabel"),
                b.archived_at ? formatDate(b.archived_at.slice(0, 10)) : null,
              ],
            ]}
          />
          <Section title={t("projects.surveysTitle")}>
            {canWrite && accepts && !creating ? (
              <Button onClick={() => setCreating(true)}>{t("projects.newSurveyButton")}</Button>
            ) : null}
            {canWrite && !accepts ? (
              <p>
                {t("projects.noNewSurveysNote", {
                  status: localizeStatus(projectStatus ?? ""),
                })}
              </p>
            ) : null}
            {creating ? (
              <NewSurveyForm buildingId={b.id} onDone={() => setCreating(false)} />
            ) : null}
            <PagedTable
              query={surveys}
              caption={t("projects.surveysTitle")}
              rowKey={(s) => s.id}
              empty={{
                title: t("projects.noSurveysTitle"),
                text: t("projects.noSurveysText"),
              }}
              columns={[
                {
                  header: t("projects.surveyCol"),
                  cell: (s) => (
                    <Link to={`/orgs/${orgId}/surveys/${s.id}`}>
                      {s.started_on ? formatDate(s.started_on) : t("projects.surveyCol")}
                    </Link>
                  ),
                },
                {
                  header: t("projects.surveyorLabel"),
                  cell: (s) => s.surveyor_name ?? t("common.noneDash"),
                },
                { header: t("common.statusLabel"), cell: (s) => <StatusBadge status={s.status} /> },
              ]}
            />
          </Section>
        </>
      )}
    </Loaded>
  );
}
