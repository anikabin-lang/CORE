/** The class names, colours and limitations of the real model, as the inference contract declares them. */
import taxonomy from "../../../../contracts/inference/v1/taxonomy.json";

export interface MaterialClass {
  code: string;
  name: string;
  material: boolean;
  colour: string;
  note?: string;
}

export const CLASSES: readonly MaterialClass[] = taxonomy.classes;
export const LIMITATIONS: readonly string[] = taxonomy.limitations;

/** The class of a prediction's label, or null for a taxonomy this screen has no colours for (the mock). */
export function classOf(
  prediction: { taxonomy: { id: string; version: string } },
  label: string | null | undefined,
): MaterialClass | null {
  const { id, version } = prediction.taxonomy;
  if (id !== taxonomy.id || version !== taxonomy.version) return null;
  return CLASSES.find((c) => c.code === label) ?? null;
}
