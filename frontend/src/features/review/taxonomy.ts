import taxonomy from "../../../../contracts/inference/v1/taxonomy.json";
import { tStandalone, type TranslationKey } from "../../i18n/I18nProvider";

export interface MaterialClass {
  code: string;
  name: string;
  material: boolean;
  colour: string;
  note?: string;
}

export type TaxonomyClass = MaterialClass;

export const TAXONOMY = taxonomy;
export const LIMITATIONS: readonly string[] = taxonomy.limitations;

const TAXONOMY_KEYS: Record<string, { name: TranslationKey; note: TranslationKey }> = {
  container: { name: "taxonomy.container.name", note: "taxonomy.container.note" },
  concrete: { name: "taxonomy.concrete.name", note: "taxonomy.concrete.note" },
  soil_fines: { name: "taxonomy.soil_fines.name", note: "taxonomy.soil_fines.note" },
  timber: { name: "taxonomy.timber.name", note: "taxonomy.timber.note" },
  plastic_rigid: { name: "taxonomy.plastic_rigid.name", note: "taxonomy.plastic_rigid.note" },
  plastic_film: { name: "taxonomy.plastic_film.name", note: "taxonomy.plastic_film.note" },
  metal_ferrous: { name: "taxonomy.metal_ferrous.name", note: "taxonomy.metal_ferrous.note" },
  textile: { name: "taxonomy.textile.name", note: "taxonomy.textile.note" },
  gypsum_plasterboard: {
    name: "taxonomy.gypsum_plasterboard.name",
    note: "taxonomy.gypsum_plasterboard.note",
  },
};

const BASE_CLASSES = new Map<string, MaterialClass>(
  (taxonomy.classes as MaterialClass[]).map((c) => [c.code, c]),
);

function localizeClass(raw: MaterialClass, t: typeof tStandalone = tStandalone): MaterialClass {
  const keys = TAXONOMY_KEYS[raw.code];
  if (!keys) return raw;
  const localizedName = t(keys.name);
  const localizedNote = t(keys.note);
  return {
    ...raw,
    name: localizedName,
    ...(localizedNote ? { note: localizedNote } : raw.note ? { note: "" } : {}),
  };
}

export function classOf(
  code: string | null | undefined,
  t: typeof tStandalone = tStandalone,
): MaterialClass | undefined {
  if (!code) return undefined;
  const raw = BASE_CLASSES.get(code);
  return raw ? localizeClass(raw, t) : undefined;
}

export function taxonomyClasses(t: typeof tStandalone = tStandalone): MaterialClass[] {
  return (taxonomy.classes as MaterialClass[]).map((raw) => localizeClass(raw, t));
}

export function isSegmentationTaxonomy(
  id: string | undefined,
  version: string | undefined,
): boolean {
  return id === taxonomy.id && version === taxonomy.version;
}
