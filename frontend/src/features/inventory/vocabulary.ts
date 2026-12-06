import type { components } from "../../api/schema";
import { tStandalone } from "../../i18n/I18nProvider";

type Item = components["schemas"]["ItemOut"];
export type Unit = Item["unit"];
export type Condition = Item["condition"];
export type ReusePotential = Item["reuse_potential"];
export type DimensionBasis = NonNullable<Item["dimension_basis"]>;

/**
 * The component categories the backend accepts today. There is no taxonomy endpoint, so
 * this is a copy of the category list ``component-categories`` / ``1`` in
 * ``backend/app/modules/inference/catalog.py``. The server still validates every category.
 */
export const COMPONENT_TAXONOMY = { id: "component-categories", version: "1" } as const;
export const COMPONENT_CATEGORIES = [
  "door",
  "window",
  "steel_beam",
  "timber_beam",
  "radiator",
  "sanitary_ware",
  "staircase",
] as const;

export const UNIT_KEYS: readonly Unit[] = ["each", "m", "m2"];
export const CONDITION_KEYS: readonly Condition[] = ["unknown", "good", "fair", "poor", "damaged"];
export const REUSE_KEYS: readonly ReusePotential[] = [
  "undetermined",
  "reusable",
  "reusable_after_repair",
  "recyclable_only",
  "not_recoverable",
];
export const DIMENSION_BASIS_KEYS: readonly DimensionBasis[] = [
  "measured",
  "estimated",
  "from_drawing",
  "ai_estimated",
];

/** "steel_beam" → "steel beam". */
export const words = (code: string): string => code.replaceAll("_", " ");

export function categoryLabel(code: string, t: typeof tStandalone = tStandalone): string {
  if ((COMPONENT_CATEGORIES as readonly string[]).includes(code)) {
    return t(`inventory.categories.${code as (typeof COMPONENT_CATEGORIES)[number]}`);
  }
  return words(code);
}

export function unitLabel(value: Unit, t: typeof tStandalone = tStandalone): string {
  return t(`inventory.units.${value}`);
}

export function conditionLabel(value: Condition, t: typeof tStandalone = tStandalone): string {
  return t(`inventory.conditions.${value}`);
}

export function reuseLabel(value: ReusePotential, t: typeof tStandalone = tStandalone): string {
  return t(`inventory.reuse.${value}`);
}

export function dimensionBasisLabel(
  value: DimensionBasis,
  t: typeof tStandalone = tStandalone,
): string {
  return t(`inventory.dimensionBases.${value}`);
}

/** "12.00" → "12", "1.50" → "1.5". */
export function amount(quantity: string, unit: Unit): string {
  const n = Number(quantity);
  const shown = Number.isFinite(n) ? String(n) : quantity;
  return unit === "each" ? shown : `${shown} ${unit === "m2" ? "m²" : "m"}`;
}

/** The API identifies people only by user id; there is no name lookup for members here. */
export function person(
  userId: string | null,
  myId: string,
  t: typeof tStandalone = tStandalone,
): string | null {
  if (!userId) return null;
  return userId === myId
    ? t("inventory.you")
    : t("inventory.memberPrefix", { id: userId.slice(0, 8) });
}
