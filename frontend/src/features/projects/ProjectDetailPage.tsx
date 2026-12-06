import { zodResolver } from "@hookform/resolvers/zod";
import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useParams } from "react-router";
import { z } from "zod";

import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SelectField, TextAreaField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { useI18n } from "../../i18n/I18nProvider";
import { nextStates, PROJECT, PROJECT_ACCEPTS_CHILDREN } from "../../lib/lifecycle";
import { can } from "../../lib/permissions";
import { blank } from "../common/format";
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

const optionalInt = (min: number, max: number, field: string, t: ReturnType<typeof useI18n>["t"]) =>
  z
    .string()
    .refine(
      (v) => v.trim() === "" || (/^\d+$/.test(v.trim()) && Number(v) >= min && Number(v) <= max),
      {
        message: t("common.wholeNumberError", { field, min, max }),
      },
    );

function buildSchema(t: ReturnType<typeof useI18n>["t"]) {
  return z.object({
    name: z
      .string()
      .trim()
      .min(1, t("common.enterName"))
      .max(200, t("common.maxChars", { max: 200 })),
    address_or_reference: z.string().max(1000, t("common.maxChars", { max: 1000 })),
    use_type: z.string(),
    storeys: optionalInt(0, 300, t("projects.storeysLabel"), t),
    year_built: optionalInt(1000, 2100, t("projects.yearBuiltLabel"), t),
    gross_floor_area_m2: z
      .string()
      .refine((v) => v.trim() === "" || (!Number.isNaN(Number(v)) && Number(v) > 0), {
        message: t("projects.floorAreaPositiveError"),
      }),
    notes: z.string().max(4000, t("common.maxChars", { max: 4000 })),
  });
}
type Values = z.infer<ReturnType<typeof buildSchema>>;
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
  const { t } = useI18n();
  const toast = useToast();
  const create = useCreateBuilding(orgId, projectId);
  const schema = useMemo(() => buildSchema(t), [t]);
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
      toast.push("info", t("projects.buildingCreatedToast", { name: v.name }));
      onDone();
    } catch (e) {
      setFormError(applyServerError(e, setError, FIELDS));
    }
  });

  return (
    <FormCard
      title={t("projects.newBuildingTitle")}
      onSubmit={(e) => void submit(e)}
      submit={t("projects.createBuildingButton")}
      busy={create.isPending}
      onCancel={onDone}
    >
      <FormGrid>
        <TextField
          label={t("projects.nameLabel")}
          error={err.name?.message}
          {...register("name")}
        />
        <SelectField
          label={t("projects.useLabelShort")}
          error={err.use_type?.message}
          {...register("use_type")}
        >
          <option value="">{t("projects.notStated")}</option>
          {USES.map((u) => (
            <option key={u} value={u}>
              {t(`projects.buildingUses.${u}`)}
            </option>
          ))}
        </SelectField>
        <TextField
          label={t("projects.storeysLabel")}
          inputMode="numeric"
          error={err.storeys?.message}
          {...register("storeys")}
        />
        <TextField
          label={t("projects.yearBuiltLabel")}
          inputMode="numeric"
          error={err.year_built?.message}
          {...register("year_built")}
        />
        <TextField
          label={t("projects.gfaLabel")}
          inputMode="decimal"
          error={err.gross_floor_area_m2?.message}
          {...register("gross_floor_area_m2")}
        />
      </FormGrid>
      <TextField
        label={t("projects.addressOrRefLabel")}
        error={err.address_or_reference?.message}
        {...register("address_or_reference")}
      />
      <TextAreaField
        label={t("projects.notesLabel")}
        error={err.notes?.message}
        {...register("notes")}
      />
      <FormError message={formError} />
    </FormCard>
  );
}

export function ProjectDetailPage() {
  const { orgId, membership } = useOrg();
  const { t, localizeStatus, formatDate, formatDateTime } = useI18n();
  const { projectId = "" } = useParams();
  const project = useProject(orgId, projectId);
  const site = useSite(orgId, project.data?.site_id ?? "");
  const buildings = useBuildings(orgId, projectId);
  const setStatus = useSetProjectStatus(orgId, projectId);
  const [creating, setCreating] = useState(false);
  const canWrite = can(membership.role, "project.write");

  const buildingUseLabel = (useType: string) =>
    (USES as readonly string[]).includes(useType)
      ? t(`projects.buildingUses.${useType as (typeof USES)[number]}`)
      : useType;

  return (
    <Loaded query={project}>
      {(p) => (
        <>
          <Breadcrumbs
            items={[
              { label: t("projects.title"), to: `/orgs/${orgId}/projects` },
              { label: p.name },
            ]}
          />
          <PageHeader
            title={p.name}
            eyebrow={t("projects.eyebrowSingle")}
            badges={<StatusBadge status={p.status} />}
          />
          <Facts
            rows={[
              [
                t("projects.siteLabel"),
                <Link key="s" to={`/orgs/${orgId}/sites/${p.site_id}`}>
                  {site.data?.name ?? t("projects.siteColFallback")}
                </Link>,
              ],
              [t("projects.referenceLabel"), p.reference],
              [t("projects.startCol"), p.start_date ? formatDate(p.start_date) : null],
              [t("projects.endCol"), p.end_date ? formatDate(p.end_date) : null],
              [t("projects.descriptionLabel"), p.description],
              [t("projects.updatedCol"), formatDateTime(p.updated_at)],
            ]}
          />
          {canWrite ? (
            <Section title={t("common.statusLabel")}>
              <StatusActions
                states={nextStates(PROJECT, p.status)}
                onMove={(s) => setStatus.mutate(s as ProjectStatus)}
                busy={setStatus.isPending}
                error={setStatus.error}
              />
              {nextStates(PROJECT, p.status).length === 0 ? (
                <p>{t("common.noFurtherStatusChanges")}</p>
              ) : null}
            </Section>
          ) : null}
          <Section title={t("projects.buildingsTitle")} note={t("projects.buildingsNote")}>
            {canWrite && PROJECT_ACCEPTS_CHILDREN.includes(p.status) && !creating ? (
              <Button onClick={() => setCreating(true)}>{t("projects.newBuildingButton")}</Button>
            ) : null}
            {canWrite && !PROJECT_ACCEPTS_CHILDREN.includes(p.status) ? (
              <p>{t("projects.noNewBuildingsNote", { status: localizeStatus(p.status) })}</p>
            ) : null}
            {creating ? (
              <NewBuildingForm projectId={p.id} onDone={() => setCreating(false)} />
            ) : null}
            <PagedTable
              query={buildings}
              caption={t("projects.buildingsTitle")}
              rowKey={(b) => b.id}
              empty={{
                title: t("projects.noBuildingsTitle"),
                text: t("projects.noBuildingsText"),
              }}
              columns={[
                {
                  header: t("projects.buildingCol"),
                  cell: (b) => <Link to={`/orgs/${orgId}/buildings/${b.id}`}>{b.name}</Link>,
                },
                {
                  header: t("projects.useLabelShort"),
                  cell: (b) => (b.use_type ? buildingUseLabel(b.use_type) : t("common.noneDash")),
                },
                {
                  header: t("projects.storeysLabel"),
                  cell: (b) => b.storeys ?? t("common.noneDash"),
                },
                {
                  header: t("projects.yearBuiltLabel"),
                  cell: (b) => b.year_built ?? t("common.noneDash"),
                },
              ]}
            />
          </Section>
        </>
      )}
    </Loaded>
  );
}
