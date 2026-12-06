import { zodResolver } from "@hookform/resolvers/zod";
import { useId, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router";
import { z } from "zod";

import { Badge } from "../../components/Badge";
import { SelectField, TextAreaField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { tStandalone, useI18n } from "../../i18n/I18nProvider";
import { blank } from "../common/format";
import { applyServerError, FormCard, FormError, FormGrid } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import styles from "./inventory.module.css";
import { DetectionPicker, type DetectionRef } from "./pickers";
import { useCreateItem, type ItemCreate } from "./queries";
import {
  categoryLabel,
  CONDITION_KEYS,
  conditionLabel,
  DIMENSION_BASIS_KEYS,
  dimensionBasisLabel,
  MOCK_COMPONENT_CATEGORIES,
  MOCK_COMPONENT_TAXONOMY,
  REUSE_KEYS,
  reuseLabel,
  UNIT_KEYS,
  unitLabel,
  type DimensionBasis,
} from "./vocabulary";

const CODE = /^[a-z][a-z0-9_.-]{0,99}$/;

export function buildDetailsSchema(t: typeof tStandalone) {
  const codeField = z
    .string()
    .trim()
    .refine((v) => v === "" || CODE.test(v), t("inventory.codeFormatErr"));
  const mm = z
    .string()
    .trim()
    .refine(
      (v) => v === "" || (/^\d+(\.\d)?$/.test(v) && Number(v) > 0 && Number(v) <= 100000),
      t("inventory.mmFormatErr"),
    );

  return z
    .object({
      category: z.string(),
      quantity: z
        .string()
        .trim()
        .refine((v) => /^\d+(\.\d{1,2})?$/.test(v) && Number(v) > 0, t("inventory.qtyPositiveErr")),
      unit: z.enum(["each", "m", "m2"]),
      condition: z.enum(["good", "fair", "poor", "damaged", "unknown"]),
      reuse_potential: z.enum([
        "reusable",
        "reusable_after_repair",
        "recyclable_only",
        "not_recoverable",
        "undetermined",
      ]),
      subcategory: codeField,
      primary_material: codeField,
      level: z.string().max(200, t("common.maxChars", { max: 200 })),
      zone_or_room: z.string().max(200, t("common.maxChars", { max: 200 })),
      location_note: z.string().max(1000, t("common.maxChars", { max: 1000 })),
      description: z.string().max(2000, t("common.maxChars", { max: 2000 })),
      width_mm: mm,
      height_mm: mm,
      depth_mm: mm,
      dimension_basis: z.union([
        z.literal(""),
        z.enum(["measured", "estimated", "from_drawing", "ai_estimated"]),
      ]),
    })
    .superRefine((v, ctx) => {
      const hasDimension = [v.width_mm, v.height_mm, v.depth_mm].some((d) => d.trim() !== "");
      if (hasDimension && v.dimension_basis === "") {
        ctx.addIssue({
          code: "custom",
          path: ["dimension_basis"],
          message: t("inventory.sizeBasisRequiredErr"),
        });
      }
      if (!hasDimension && v.dimension_basis !== "") {
        ctx.addIssue({
          code: "custom",
          path: ["width_mm"],
          message: t("inventory.giveOneDimErr"),
        });
      }
    });
}

export const detailsSchema = buildDetailsSchema(tStandalone);
type Values = z.infer<typeof detailsSchema>;

const FIELDS = [
  "category",
  "quantity",
  "unit",
  "condition",
  "reuse_potential",
  "subcategory",
  "primary_material",
  "level",
  "zone_or_room",
  "location_note",
  "description",
  "width_mm",
  "height_mm",
  "depth_mm",
  "dimension_basis",
] as const;

/** The descriptive part of a create body, from the form's strings. */
function describe(v: Values): Omit<ItemCreate, "source"> {
  const dims = {
    width_mm: blank(v.width_mm),
    height_mm: blank(v.height_mm),
    depth_mm: blank(v.depth_mm),
  };
  const sized = Object.values(dims).some((d) => d !== null);
  return {
    quantity: v.quantity.trim(),
    unit: v.unit,
    condition: v.condition,
    reuse_potential: v.reuse_potential,
    subcategory: blank(v.subcategory),
    primary_material: blank(v.primary_material),
    level: blank(v.level),
    zone_or_room: blank(v.zone_or_room),
    location_note: blank(v.location_note),
    description: blank(v.description),
    ...(sized ? { ...dims, dimension_basis: v.dimension_basis as DimensionBasis } : {}),
  };
}

type Mode = "reviewed_detection" | "manual";

/**
 * A draft inventory item, always created by an explicit request (D-028): from a reviewed
 * detection (the category comes from it) or manually (a category of the mock taxonomy).
 */
export function CreateItemForm({ surveyId, onDone }: { surveyId: string; onDone: () => void }) {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const toast = useToast();
  const navigate = useNavigate();
  const create = useCreateItem(orgId, surveyId);
  const schema = useMemo(() => buildDetailsSchema(t), [t]);
  const [mode, setMode] = useState<Mode>("reviewed_detection");
  const [detection, setDetection] = useState<DetectionRef | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const group = useId();
  const { register, handleSubmit, setError, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      category: "",
      quantity: "1",
      unit: "each",
      condition: "unknown",
      reuse_potential: "undetermined",
      subcategory: "",
      primary_material: "",
      level: "",
      zone_or_room: "",
      location_note: "",
      description: "",
      width_mm: "",
      height_mm: "",
      depth_mm: "",
      dimension_basis: "",
    },
  });
  const err = formState.errors;

  const submit = handleSubmit(async (v) => {
    setFormError(null);
    let body: ItemCreate;
    if (mode === "manual") {
      if (v.category === "") {
        setError("category", { message: t("inventory.chooseCategoryErr") });
        return;
      }
      body = { source: "manual", category: v.category, ...describe(v) };
    } else {
      if (!detection) {
        setFormError(t("inventory.chooseDetectionFirstErr"));
        return;
      }
      body = { source: "reviewed_detection", ...detection, ...describe(v) };
    }
    try {
      const item = await create.mutateAsync(body);
      toast.push("info", t("inventory.draftCreatedToast"));
      void navigate(`/orgs/${orgId}/inventory-items/${item.id}`);
    } catch (e) {
      setFormError(applyServerError(e, setError, FIELDS));
    }
  });

  return (
    <FormCard
      title={t("inventory.newItemTitle")}
      onSubmit={(e) => void submit(e)}
      submit={t("inventory.createDraftBtn")}
      busy={create.isPending}
      onCancel={onDone}
    >
      <fieldset className={styles.tabs}>
        <legend>{t("inventory.recordedFromLegend")}</legend>
        <label>
          <input
            type="radio"
            name={group}
            checked={mode === "reviewed_detection"}
            onChange={() => setMode("reviewed_detection")}
          />
          {t("inventory.reviewedDetectionOpt")}
        </label>
        <label>
          <input
            type="radio"
            name={group}
            checked={mode === "manual"}
            onChange={() => setMode("manual")}
          />
          {t("inventory.manualEntryOpt")}
        </label>
      </fieldset>

      {mode === "reviewed_detection" ? (
        <>
          <p className={styles.notice}>{t("inventory.detectionNotice")}</p>
          <DetectionPicker surveyId={surveyId} value={detection} onChange={setDetection} />
        </>
      ) : (
        <>
          <p className={styles.notice}>
            <Badge tone="mock">MOCK TAXONOMY</Badge>{" "}
            {t("inventory.mockTaxonomyNotice", {
              id: MOCK_COMPONENT_TAXONOMY.id,
              version: MOCK_COMPONENT_TAXONOMY.version,
            })}
          </p>
          <SelectField
            label={t("inventory.categoryLabel")}
            error={err.category?.message}
            {...register("category")}
          >
            <option value="">{t("inventory.chooseCategoryOpt")}</option>
            {MOCK_COMPONENT_CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {categoryLabel(c, t)}
              </option>
            ))}
          </SelectField>
        </>
      )}

      <FormGrid>
        <TextField
          label={t("inventory.quantityLabel")}
          inputMode="decimal"
          error={err.quantity?.message}
          {...register("quantity")}
        />
        <SelectField label={t("inventory.unitLabel")} {...register("unit")}>
          {UNIT_KEYS.map((v) => (
            <option key={v} value={v}>
              {unitLabel(v, t)}
            </option>
          ))}
        </SelectField>
        <SelectField label={t("inventory.conditionLabel")} {...register("condition")}>
          {CONDITION_KEYS.map((v) => (
            <option key={v} value={v}>
              {conditionLabel(v, t)}
            </option>
          ))}
        </SelectField>
        <SelectField label={t("inventory.reuseLabel")} {...register("reuse_potential")}>
          {REUSE_KEYS.map((v) => (
            <option key={v} value={v}>
              {reuseLabel(v, t)}
            </option>
          ))}
        </SelectField>
        <TextField
          label={t("inventory.subcatCodeLabel")}
          error={err.subcategory?.message}
          {...register("subcategory")}
        />
        <TextField
          label={t("inventory.primaryMaterialCodeLabel")}
          error={err.primary_material?.message}
          {...register("primary_material")}
        />
        <TextField
          label={t("inventory.levelLabel")}
          error={err.level?.message}
          {...register("level")}
        />
        <TextField
          label={t("inventory.zoneLabel")}
          error={err.zone_or_room?.message}
          {...register("zone_or_room")}
        />
        <TextField
          label={t("inventory.widthMmLabel")}
          inputMode="decimal"
          error={err.width_mm?.message}
          {...register("width_mm")}
        />
        <TextField
          label={t("inventory.heightMmLabel")}
          inputMode="decimal"
          error={err.height_mm?.message}
          {...register("height_mm")}
        />
        <TextField
          label={t("inventory.depthMmLabel")}
          inputMode="decimal"
          error={err.depth_mm?.message}
          {...register("depth_mm")}
        />
        <SelectField
          label={t("inventory.sizeBasisLabel")}
          error={err.dimension_basis?.message}
          {...register("dimension_basis")}
        >
          <option value="">{t("inventory.noDimensionsOpt")}</option>
          {DIMENSION_BASIS_KEYS.map((v) => (
            <option key={v} value={v}>
              {dimensionBasisLabel(v, t)}
            </option>
          ))}
        </SelectField>
      </FormGrid>
      <TextAreaField
        label={t("inventory.locationNoteLabel")}
        error={err.location_note?.message}
        {...register("location_note")}
      />
      <TextAreaField
        label={t("inventory.descriptionLabel")}
        error={err.description?.message}
        {...register("description")}
      />
      <FormError message={formError} />
    </FormCard>
  );
}
