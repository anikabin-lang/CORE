export type Language = "en" | "hi";

export const LANGUAGES: readonly Language[] = ["en", "hi"];
export const LANGUAGE_STORAGE_KEY = "core.language";

export const LOCALE_BY_LANGUAGE: Record<Language, string> = {
  en: "en-IN",
  hi: "hi-IN",
};

/**
 * Recursive structural parity contract: every leaf string in the English dictionary
 * must exist at the exact same path in the Hindi dictionary, with no missing or extra keys.
 */
export type DeepStringTree<T> = {
  readonly [K in keyof T]: T[K] extends string ? string : DeepStringTree<T[K]>;
};

type DotPaths<T, Prefix extends string = ""> = T extends string
  ? Prefix
  : {
      [K in Extract<keyof T, string>]: DotPaths<T[K], Prefix extends "" ? K : `${Prefix}.${K}`>;
    }[Extract<keyof T, string>];

export type TranslationVars = Record<string, string | number>;

export function interpolate(template: string, vars?: TranslationVars): string {
  if (!vars) return template;
  return template.replace(/\{([a-zA-Z0-9_]+)\}/g, (full, key: string) => {
    const val = vars[key];
    return val === undefined ? full : String(val);
  });
}

export function extractPlaceholders(template: string): string[] {
  const matches = template.match(/\{([a-zA-Z0-9_]+)\}/g) ?? [];
  return [...new Set(matches.map((m) => m.slice(1, -1)))].sort();
}

export function resolvePath(dict: Record<string, unknown>, path: string): string | undefined {
  let cur: unknown = dict;
  for (const part of path.split(".")) {
    if (cur && typeof cur === "object" && part in cur) {
      cur = (cur as Record<string, unknown>)[part];
    } else {
      return undefined;
    }
  }
  return typeof cur === "string" ? cur : undefined;
}

export function flattenDictionary(
  dict: Record<string, unknown>,
  prefix = "",
): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(dict)) {
    const next = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") {
      out[next] = value;
    } else if (value && typeof value === "object") {
      Object.assign(out, flattenDictionary(value as Record<string, unknown>, next));
    }
  }
  return out;
}

export type PathsOf<T> = DotPaths<T>;
