import { zodResolver } from "@hookform/resolvers/zod";
import { useId, useState } from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router";
import { z } from "zod";

import { Badge } from "../../components/Badge";
import { SelectField, TextAreaField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { blank } from "../common/format";
import { applyServerError, FormCard, FormError, FormGrid } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import styles from "./inventory.module.css";
import { DetectionPicker, type DetectionRef } from "./pickers";
import { useCreateItem, type ItemCreate } from "./queries";
import {
  CONDITIONS,
  DIMENSION_BASES,
  MOCK_COMPONENT_CATEGORIES,
  MOCK_COMPONENT_TAXONOMY,
  REUSE,
  UNITS,
  words,
  type DimensionBasis,
} from "./vocabulary";

const CODE = /^[a-z][a-z0-9_.-]{0,99}$/;
const codeField = z
  .string()
  .trim()
  .refine((v) => v === "" || CODE.test(v), "Lower-case letters, digits, '_', '.' or '-'");
const mm = z
  .string()
  .trim()
  .refine(
    (v) => v === "" || (/^\d+(\.\d)?$/.test(v) && Number(v) > 0 && Number(v) <= 100000),
    "Millimetres above 0 and up to 100000, one decimal place",
  );

export const detailsSchema = z
  .object({
    category: z.string(),
    quantity: z
      .string()
      .trim()
      .refine((v) => /^\d+(\.\d{1,2})?$/.test(v) && Number(v) > 0, "A quantity above 0"),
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
    level: z.string().max(200, "At most 200 characters"),
    zone_or_room: z.string().max(200, "At most 200 characters"),
    location_note: z.string().max(1000, "At most 1000 characters"),
    description: z.string().max(2000, "At most 2000 characters"),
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
        message: "Say how the size was found",
      });
    }
    if (!hasDimension && v.dimension_basis !== "") {
      ctx.addIssue({ code: "custom", path: ["width_mm"], message: "Give at least one dimension" });
    }
  });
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
  const toast = useToast();
  const navigate = useNavigate();
  const create = useCreateItem(orgId, surveyId);
  const [mode, setMode] = useState<Mode>("reviewed_detection");
  const [detection, setDetection] = useState<DetectionRef | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const group = useId();
  const { register, handleSubmit, setError, formState } = useForm<Values>({
    resolver: zodResolver(detailsSchema),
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
        setError("category", { message: "Choose the component category" });
        return;
      }
      body = { source: "manual", category: v.category, ...describe(v) };
    } else {
      if (!detection) {
        setFormError("Choose a reviewed detection first.");
        return;
      }
      body = { source: "reviewed_detection", ...detection, ...describe(v) };
    }
    try {
      const item = await create.mutateAsync(body);
      toast.push("info", "Draft inventory item created.");
      void navigate(`/orgs/${orgId}/inventory-items/${item.id}`);
    } catch (e) {
      setFormError(applyServerError(e, setError, FIELDS));
    }
  });

  return (
    <FormCard
      title="New inventory item"
      onSubmit={(e) => void submit(e)}
      submit="Create draft item"
      busy={create.isPending}
      onCancel={onDone}
    >
      <fieldset className={styles.tabs}>
        <legend>Recorded from</legend>
        <label>
          <input
            type="radio"
            name={group}
            checked={mode === "reviewed_detection"}
            onChange={() => setMode("reviewed_detection")}
          />
          A reviewed detection
        </label>
        <label>
          <input
            type="radio"
            name={group}
            checked={mode === "manual"}
            onChange={() => setMode("manual")}
          />
          Manual entry
        </label>
      </fieldset>

      {mode === "reviewed_detection" ? (
        <>
          <p className={styles.notice}>
            Only a component detection whose current review is accepted or corrected, or a component
            a reviewer added, can support an item. Its category and photograph come from the
            detection. A detection can support one active item; if it is already linked the server
            says so.
          </p>
          <DetectionPicker surveyId={surveyId} value={detection} onChange={setDetection} />
        </>
      ) : (
        <>
          <p className={styles.notice}>
            <Badge tone="mock">MOCK TAXONOMY</Badge> Categories come from the provisional taxonomy{" "}
            {MOCK_COMPONENT_TAXONOMY.id} / {MOCK_COMPONENT_TAXONOMY.version}. Add photographs from
            the item page after it is created.
          </p>
          <SelectField label="Category" error={err.category?.message} {...register("category")}>
            <option value="">Choose a category</option>
            {MOCK_COMPONENT_CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {words(c)}
              </option>
            ))}
          </SelectField>
        </>
      )}

      <FormGrid>
        <TextField
          label="Quantity"
          inputMode="decimal"
          error={err.quantity?.message}
          {...register("quantity")}
        />
        <SelectField label="Unit" {...register("unit")}>
          {UNITS.map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </SelectField>
        <SelectField label="Condition" {...register("condition")}>
          {CONDITIONS.map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </SelectField>
        <SelectField label="Reuse potential" {...register("reuse_potential")}>
          {REUSE.map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </SelectField>
        <TextField
          label="Subcategory code"
          error={err.subcategory?.message}
          {...register("subcategory")}
        />
        <TextField
          label="Primary material code"
          error={err.primary_material?.message}
          {...register("primary_material")}
        />
        <TextField label="Level" error={err.level?.message} {...register("level")} />
        <TextField
          label="Zone or room"
          error={err.zone_or_room?.message}
          {...register("zone_or_room")}
        />
        <TextField
          label="Width (mm)"
          inputMode="decimal"
          error={err.width_mm?.message}
          {...register("width_mm")}
        />
        <TextField
          label="Height (mm)"
          inputMode="decimal"
          error={err.height_mm?.message}
          {...register("height_mm")}
        />
        <TextField
          label="Depth (mm)"
          inputMode="decimal"
          error={err.depth_mm?.message}
          {...register("depth_mm")}
        />
        <SelectField
          label="Size basis"
          error={err.dimension_basis?.message}
          {...register("dimension_basis")}
        >
          <option value="">No dimensions</option>
          {DIMENSION_BASES.map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </SelectField>
      </FormGrid>
      <TextAreaField
        label="Location note"
        error={err.location_note?.message}
        {...register("location_note")}
      />
      <TextAreaField
        label="Description"
        error={err.description?.message}
        {...register("description")}
      />
      <FormError message={formError} />
    </FormCard>
  );
}
