import type { components } from "../../api/schema";

type Item = components["schemas"]["ItemOut"];
export type Unit = Item["unit"];
export type Condition = Item["condition"];
export type ReusePotential = Item["reuse_potential"];
export type DimensionBasis = NonNullable<Item["dimension_basis"]>;

/**
 * The component categories the backend accepts today. There is no taxonomy endpoint, so
 * this is a copy of the labels of the **mock** taxonomy ``mock-components`` / ``mock-0``
 * in ``backend/app/modules/inference/mock_fixtures/pre_demolition_components.json``
 * (D-027, D-028: pending Krish). The server still validates every category.
 */
export const MOCK_COMPONENT_TAXONOMY = { id: "mock-components", version: "mock-0" } as const;
export const MOCK_COMPONENT_CATEGORIES = [
  "door",
  "window",
  "steel_beam",
  "timber_beam",
  "radiator",
  "sanitary_ware",
  "staircase",
] as const;

export const UNITS: readonly [Unit, string][] = [
  ["each", "each"],
  ["m", "metres (m)"],
  ["m2", "square metres (m²)"],
];

export const CONDITIONS: readonly [Condition, string][] = [
  ["unknown", "Unknown"],
  ["good", "Good"],
  ["fair", "Fair"],
  ["poor", "Poor"],
  ["damaged", "Damaged"],
];

export const REUSE: readonly [ReusePotential, string][] = [
  ["undetermined", "Undetermined"],
  ["reusable", "Reusable"],
  ["reusable_after_repair", "Reusable after repair"],
  ["recyclable_only", "Recyclable only"],
  ["not_recoverable", "Not recoverable"],
];

export const DIMENSION_BASES: readonly [DimensionBasis, string][] = [
  ["measured", "Measured"],
  ["estimated", "Estimated"],
  ["from_drawing", "From drawing"],
  ["ai_estimated", "AI estimated"],
];

/** "steel_beam" → "steel beam". */
export const words = (code: string): string => code.replaceAll("_", " ");

export function labelOf<T extends string>(options: readonly [T, string][], value: T): string {
  return options.find(([v]) => v === value)?.[1] ?? words(value);
}

/** True when the item's category comes from a mock taxonomy (labelled in the UI, D-005). */
export const isMockTaxonomy = (taxonomyId: string): boolean => taxonomyId.startsWith("mock-");

/** "12.00" → "12", "1.50" → "1.5". */
export function amount(quantity: string, unit: Unit): string {
  const n = Number(quantity);
  const shown = Number.isFinite(n) ? String(n) : quantity;
  return unit === "each" ? shown : `${shown} ${unit === "m2" ? "m²" : "m"}`;
}

/** The API identifies people only by user id; there is no name lookup for members here. */
export function person(userId: string | null, myId: string): string | null {
  if (!userId) return null;
  return userId === myId ? "You" : `Member ${userId.slice(0, 8)}`;
}
