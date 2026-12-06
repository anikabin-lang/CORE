import type { FieldErrors, UseFormRegister } from "react-hook-form";
import { z } from "zod";

import type { components } from "../../api/schema";
import { SelectField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { tStandalone, useI18n } from "../../i18n/I18nProvider";
import { blank } from "../common/format";
import { FormGrid } from "../common/ui";

export const wbFields = z.object({
  mode: z.enum(["net", "gross_tare"]),
  unit: z.enum(["kg", "t"]),
  net: z.string(),
  gross: z.string(),
  tare: z.string(),
  measured_at: z.string(),
  ticket_reference: z.string().max(100, tStandalone("common.maxChars", { max: 100 })),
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
export function checkWeighbridge(
  v: WbValues,
  ctx: z.RefinementCtx,
  t: typeof tStandalone = tStandalone,
): void {
  const bad = (path: keyof WbValues, message: string) =>
    ctx.addIssue({ code: "custom", path: [path], message });
  const decimals = v.unit === "kg" ? 3 : 6;
  const unitText = v.unit === "kg" ? t("loads.wbKgUnit") : t("loads.wbTonnesUnit");
  const weight = (field: "net" | "gross" | "tare", name: string) => {
    const n = num(v[field]);
    if (Number.isNaN(n) || n < 0) {
      return bad(field, t("loads.wbEnterNumber", { field: name }));
    }
    const fraction = v[field].trim().split(".")[1] ?? "";
    if (fraction.length > decimals) {
      bad(field, t("loads.wbMaxDecimals", { decimals, unit: unitText }));
    }
  };
  if (v.mode === "net") {
    weight("net", t("loads.wbNetFieldRef"));
    if (num(v.net) <= 0) bad("net", t("loads.wbNetAboveZero"));
  } else {
    weight("gross", t("loads.wbGrossFieldRef"));
    weight("tare", t("loads.wbTareFieldRef"));
    if (num(v.tare) >= num(v.gross)) bad("tare", t("loads.wbTareBelowGross"));
  }
  if (v.measured_at === "" || Number.isNaN(new Date(v.measured_at).getTime())) {
    bad("measured_at", t("loads.wbWeighedAtRequired"));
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
  const { t } = useI18n();
  return (
    <>
      <FormGrid>
        <SelectField
          label={t("loads.wbGivenAsLabel")}
          error={errors.mode?.message}
          {...register("mode")}
        >
          <option value="net">{t("loads.wbNetOnly")}</option>
          <option value="gross_tare">{t("loads.wbGrossTare")}</option>
        </SelectField>
        <SelectField
          label={t("loads.wbUnitLabel")}
          error={errors.unit?.message}
          {...register("unit")}
        >
          <option value="kg">{t("loads.wbKgUnit")}</option>
          <option value="t">{t("loads.wbTonnesUnit")}</option>
        </SelectField>
        {mode === "net" ? (
          <TextField
            label={t("loads.wbNetLabel")}
            inputMode="decimal"
            error={errors.net?.message}
            {...register("net")}
          />
        ) : (
          <>
            <TextField
              label={t("loads.wbGrossField")}
              inputMode="decimal"
              error={errors.gross?.message}
              {...register("gross")}
            />
            <TextField
              label={t("loads.wbTareField")}
              inputMode="decimal"
              error={errors.tare?.message}
              {...register("tare")}
            />
          </>
        )}
        <TextField
          label={t("loads.wbWeighedAtLabel")}
          type="datetime-local"
          error={errors.measured_at?.message}
          {...register("measured_at")}
        />
        <TextField
          label={t("loads.wbTicketLabel")}
          error={errors.ticket_reference?.message}
          {...register("ticket_reference")}
        />
      </FormGrid>
    </>
  );
}
