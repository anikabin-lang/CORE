import type { FieldErrors, UseFormRegister } from "react-hook-form";
import { z } from "zod";

import type { components } from "../../api/schema";
import { SelectField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { blank } from "../common/format";
import { FormGrid } from "../common/ui";

export const wbFields = z.object({
  mode: z.enum(["net", "gross_tare"]),
  unit: z.enum(["kg", "t"]),
  net: z.string(),
  gross: z.string(),
  tare: z.string(),
  measured_at: z.string(),
  ticket_reference: z.string().max(100, "At most 100 characters"),
});
export type WbValues = z.infer<typeof wbFields>;
export const WB_NAMES = ["mode", "unit", "net", "gross", "tare", "measured_at", "ticket_reference"];

export const wbDefaults: WbValues = {
  mode: "net",
  unit: "kg",
  net: "",
  gross: "",
  tare: "",
  measured_at: "",
  ticket_reference: "",
};

const num = (v: string) => (v.trim() === "" ? NaN : Number(v));

/** The backend's weighbridge rules, checked early so the person fixes them before sending. */
export function checkWeighbridge(v: WbValues, ctx: z.RefinementCtx): void {
  const bad = (path: keyof WbValues, message: string) =>
    ctx.addIssue({ code: "custom", path: [path], message });
  const decimals = v.unit === "kg" ? 3 : 6;
  const weight = (field: "net" | "gross" | "tare", name: string) => {
    const n = num(v[field]);
    if (Number.isNaN(n) || n < 0) return bad(field, `Enter ${name} as a number, 0 or more`);
    const fraction = v[field].trim().split(".")[1] ?? "";
    if (fraction.length > decimals) bad(field, `At most ${decimals} decimals in ${v.unit}`);
  };
  if (v.mode === "net") {
    weight("net", "the net weight");
    if (num(v.net) <= 0) bad("net", "The net weight must be above 0");
  } else {
    weight("gross", "the gross weight");
    weight("tare", "the tare weight");
    if (num(v.tare) >= num(v.gross)) bad("tare", "The tare must be below the gross weight");
  }
  if (v.measured_at === "" || Number.isNaN(new Date(v.measured_at).getTime())) {
    bad("measured_at", "Enter when the vehicle was weighed");
  }
}

type WeighbridgeBody = components["schemas"]["WeighbridgeCreate"];

/** ``datetime-local`` has no time zone; the backend requires one, so send an instant. */
export function toWeighbridgeBody(v: WbValues): WeighbridgeBody {
  const weights =
    v.mode === "net" ? { net: v.net.trim() } : { gross: v.gross.trim(), tare: v.tare.trim() };
  return {
    unit: v.unit,
    measured_at: new Date(v.measured_at).toISOString(),
    ticket_reference: blank(v.ticket_reference),
    ...weights,
  };
}

export function WeighbridgeFields({
  register,
  errors,
  mode,
}: {
  register: UseFormRegister<WbValues>;
  errors: FieldErrors<WbValues>;
  mode: WbValues["mode"];
}) {
  return (
    <>
      <FormGrid>
        <SelectField label="Weights given as" error={errors.mode?.message} {...register("mode")}>
          <option value="net">Net weight only</option>
          <option value="gross_tare">Gross and tare</option>
        </SelectField>
        <SelectField label="Unit" error={errors.unit?.message} {...register("unit")}>
          <option value="kg">kg</option>
          <option value="t">tonnes</option>
        </SelectField>
        {mode === "net" ? (
          <TextField
            label="Net weight"
            inputMode="decimal"
            error={errors.net?.message}
            {...register("net")}
          />
        ) : (
          <>
            <TextField
              label="Gross weight"
              inputMode="decimal"
              error={errors.gross?.message}
              {...register("gross")}
            />
            <TextField
              label="Tare weight"
              inputMode="decimal"
              error={errors.tare?.message}
              {...register("tare")}
            />
          </>
        )}
        <TextField
          label="Weighed at"
          type="datetime-local"
          error={errors.measured_at?.message}
          {...register("measured_at")}
        />
        <TextField
          label="Ticket reference"
          error={errors.ticket_reference?.message}
          {...register("ticket_reference")}
        />
      </FormGrid>
    </>
  );
}
