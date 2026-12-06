import { useMemo, useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Truck } from "lucide-react";
import { useForm, useWatch } from "react-hook-form";
import { Link, useNavigate, useSearchParams } from "react-router";
import { z } from "zod";

import { Button } from "../../components/Button";
import { SelectField } from "../../components/Fields";
import { EmptyState } from "../../components/States";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { useI18n } from "../../i18n/I18nProvider";
import { can } from "../../lib/permissions";
import { blank } from "../common/format";
import { Breadcrumbs, FormError, FormGrid, PageHeader, applyServerError } from "../common/ui";
import {
  WB_NAMES,
  WeighbridgeFields,
  checkWeighbridge,
  toWeighbridgeBody,
  wbDefaults,
  wbFields,
} from "../loads/weighbridge";
import { useOrg } from "../organizations/OrgContext";
import { useProjectOptions } from "../projects/queries";

import { useCreateGuidedInspection } from "./queries";
import styles from "./StartInspectionPage.module.css";

function buildGuidedSchema(t: ReturnType<typeof useI18n>["t"]) {
  return z
    .object({
      project_mode: z.enum(["new", "existing"]),
      project_id: z.string(),
      project_name: z.string().max(200, t("common.maxChars", { max: 200 })),
      location: z.string().max(1000, t("common.maxChars", { max: 1000 })),
      load_reference: z.string().max(100, t("common.maxChars", { max: 100 })),
      vehicle_registration: z.string().max(50, t("common.maxChars", { max: 50 })),
      level: z.string().max(100, t("common.maxChars", { max: 100 })),
      zone_or_room: z.string().max(200, t("common.maxChars", { max: 200 })),
      withWeighbridge: z.boolean(),
      ...wbFields.shape,
    })
    .superRefine((v, ctx) => {
      if (v.project_mode === "new") {
        if (v.project_name.trim() === "") {
          ctx.addIssue({
            code: "custom",
            path: ["project_name"],
            message: t("start.errProjectNameRequired"),
          });
        }
        if (v.location.trim() === "") {
          ctx.addIssue({
            code: "custom",
            path: ["location"],
            message: t("start.errLocationRequired"),
          });
        }
      } else if (v.project_id === "") {
        ctx.addIssue({
          code: "custom",
          path: ["project_id"],
          message: t("start.errExistingProjectRequired"),
        });
      }
      if (v.withWeighbridge) {
        checkWeighbridge(v, ctx, t);
      }
    });
}

type Values = z.infer<ReturnType<typeof buildGuidedSchema>>;

const SERVER_FIELDS = [
  "project_id",
  "project_name",
  "location",
  "load_reference",
  "vehicle_registration",
  "level",
  "zone_or_room",
  ...WB_NAMES,
];

const renameField = (field: string) => field.replace(/^weighbridge\./, "");

/** The request body for a guided inspection, from what the form holds. */
function buildBody(v: Values) {
  const isNew = v.project_mode === "new";
  return {
    workflow_type: "after_demolition" as const,
    project_id: isNew ? null : v.project_id,
    project_name: isNew ? blank(v.project_name) : null,
    location: isNew ? blank(v.location) : null,
    load_reference: blank(v.load_reference),
    vehicle_registration: blank(v.vehicle_registration),
    level: blank(v.level),
    zone_or_room: blank(v.zone_or_room),
    weighbridge: v.withWeighbridge ? toWeighbridgeBody(v) : null,
  };
}

function ReadOnlyNotice() {
  const { t } = useI18n();
  return (
    <div className={styles.page}>
      <Breadcrumbs
        items={[{ label: t("nav.home"), to: `..` }, { label: t("inspections.startButton") }]}
      />
      <EmptyState title={t("start.readOnlyTitle")}>{t("start.readOnlyBody")}</EmptyState>
    </div>
  );
}

/** Switches between creating a new project and reusing an existing one. */
function ProjectModeBar({
  mode,
  onSwitch,
}: {
  mode: Values["project_mode"];
  onSwitch: () => void;
}) {
  const { t } = useI18n();
  const isNew = mode === "new";
  return (
    <div className={styles.modeBar}>
      <span className={styles.legend}>
        {isNew ? t("start.step2New") : t("start.step2Existing")}
      </span>
      <button type="button" className={styles.linkBtn} onClick={onSwitch}>
        {isNew ? t("start.switchToExisting") : t("start.createNewProjectLink")}
      </button>
    </div>
  );
}

export function StartInspectionPage() {
  const { orgId, membership } = useOrg();
  const { t } = useI18n();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const toast = useToast();
  const create = useCreateGuidedInspection(orgId);
  const guidedSchema = useMemo(() => buildGuidedSchema(t), [t]);

  const canInspect = can(membership.role, "inspection.write");
  const canCreateProject =
    can(membership.role, "project.write") && can(membership.role, "site.write");
  const projects = useProjectOptions(orgId, canInspect);
  const reusableProjects = (projects.data?.items ?? []).filter(
    (p) => p.status === "planned" || p.status === "active",
  );

  const initialProjectId = params.get("project_id") ?? "";
  const initialMode: Values["project_mode"] =
    !canCreateProject || initialProjectId !== "" ? "existing" : "new";

  const [formError, setFormError] = useState<string | null>(null);
  const [idemKey, setIdemKey] = useState(() => crypto.randomUUID());

  const { register, handleSubmit, setError, setValue, control, formState } = useForm<Values>({
    resolver: zodResolver(guidedSchema),
    defaultValues: {
      ...wbDefaults,
      project_mode: initialMode,
      project_id: initialProjectId,
      project_name: "",
      location: "",
      load_reference: "",
      vehicle_registration: "",
      level: "",
      zone_or_room: "",
      withWeighbridge: false,
    },
  });

  const projectMode = useWatch({ control, name: "project_mode" });
  const withWb = useWatch({ control, name: "withWeighbridge" });
  const wbMode = useWatch({ control, name: "mode" });
  const fieldError = (name: keyof Values) => formState.errors[name]?.message;

  if (!canInspect) return <ReadOnlyNotice />;

  const onSubmit = handleSubmit(async (v) => {
    setFormError(null);
    const body = buildBody(v);
    try {
      const res = await create.mutateAsync({ body, idempotencyKey: idemKey });
      toast.push("info", t("start.readyToast"));
      void navigate(`/orgs/${orgId}/inspections/${res.inspection_id}`);
    } catch (e) {
      setIdemKey(crypto.randomUUID());
      setFormError(applyServerError(e, setError, SERVER_FIELDS, renameField));
    }
  });

  const resetIdempotency = () => {
    setIdemKey(crypto.randomUUID());
  };

  return (
    <div className={styles.page}>
      <Breadcrumbs
        items={[{ label: t("nav.home"), to: ".." }, { label: t("inspections.startButton") }]}
      />
      <PageHeader
        eyebrow={t("start.eyebrow")}
        title={t("start.title")}
        description={t("start.description")}
      />

      <form
        className={styles.card}
        aria-label={t("start.formLabel")}
        onChange={resetIdempotency}
        onSubmit={(e) => void onSubmit(e)}
        noValidate
      >
        <div className={styles.workflowSummary} aria-label={t("dashboard.afterCardAria")}>
          <span className={`${styles.choiceTag} ${styles.tagMint}`}>
            <Truck size={14} aria-hidden="true" />
            {t("dashboard.workflowAfter")}
          </span>
          <strong>{t("start.afterTitle")}</strong>
          <span>{t("start.afterDesc")}</span>
        </div>

        {canCreateProject && reusableProjects.length > 0 ? (
          <ProjectModeBar
            mode={projectMode}
            onSwitch={() => {
              resetIdempotency();
              setValue("project_mode", projectMode === "new" ? "existing" : "new");
            }}
          />
        ) : null}

        {projectMode === "new" ? (
          <div className={styles.fields}>
            <FormGrid>
              <TextField
                label={t("start.projectNameLabel")}
                placeholder={t("start.projectNamePlaceholder")}
                required
                error={fieldError("project_name")}
                {...register("project_name")}
              />
              <TextField
                label={t("start.projectLocationLabel")}
                placeholder={t("start.projectLocationPlaceholder")}
                required
                error={fieldError("location")}
                {...register("location")}
              />
            </FormGrid>
          </div>
        ) : (
          <div className={styles.fields}>
            {reusableProjects.length === 0 ? (
              <EmptyState title={t("start.noActiveProjectsTitle")}>
                {canCreateProject
                  ? t("start.noActiveProjectsCanCreate")
                  : t("start.noActiveProjectsReadOnly")}
              </EmptyState>
            ) : (
              <div className={styles.selectWrap}>
                <SelectField
                  label={t("start.existingProjectLabel")}
                  required
                  error={fieldError("project_id")}
                  {...register("project_id")}
                >
                  <option value="">{t("common.chooseProjectOption")}</option>
                  {reusableProjects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                      {p.reference ? ` (${p.reference})` : ""}
                    </option>
                  ))}
                </SelectField>
              </div>
            )}
          </div>
        )}

        <details className={styles.optional}>
          <summary>{t("start.afterOptionalToggle")}</summary>
          <div className={styles.optionalBody}>
            <FormGrid>
              <TextField
                label={t("start.loadRefLabel")}
                placeholder={t("start.loadRefPlaceholder")}
                error={fieldError("load_reference")}
                {...register("load_reference")}
              />
              <TextField
                label={t("start.vehicleRegLabel")}
                placeholder={t("start.vehicleRegPlaceholder")}
                error={fieldError("vehicle_registration")}
                {...register("vehicle_registration")}
              />
              <TextField
                label={t("start.levelLabel")}
                placeholder={t("start.levelPlaceholder")}
                error={fieldError("level")}
                {...register("level")}
              />
              <TextField
                label={t("start.zoneLabel")}
                placeholder={t("start.zonePlaceholder")}
                error={fieldError("zone_or_room")}
                {...register("zone_or_room")}
              />
            </FormGrid>

            <label className={styles.check}>
              <input type="checkbox" {...register("withWeighbridge")} />
              {t("start.recordWeighbridgeNow")}
            </label>
            {withWb ? (
              <WeighbridgeFields register={register} errors={formState.errors} mode={wbMode} />
            ) : null}
          </div>
        </details>

        <FormError message={formError} />

        <div className={styles.actions}>
          <Button type="submit" busy={create.isPending}>
            {t("start.submitButton")}
          </Button>
          <Link to=".." className={styles.cancelLink}>
            {t("common.cancel")}
          </Link>
        </div>
      </form>
    </div>
  );
}
