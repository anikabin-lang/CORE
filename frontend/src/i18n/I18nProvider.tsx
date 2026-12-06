import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import type { MaterialClass } from "../features/review/taxonomy";

import { en, type TranslationDictionary } from "./en";
import {
  interpolate,
  LANGUAGE_STORAGE_KEY,
  LOCALE_BY_LANGUAGE,
  resolvePath,
  type Language,
  type PathsOf,
  type TranslationVars,
} from "./types";

export type TranslationKey = PathsOf<TranslationDictionary>;

const DICTS: Record<Language, Record<string, unknown> | null> = {
  en,
  hi: null,
};

let hiLoadPromise: Promise<Record<string, unknown>> | null = null;

export function loadHindiDictionary(): Promise<Record<string, unknown>> {
  if (DICTS.hi) return Promise.resolve(DICTS.hi);
  if (!hiLoadPromise) {
    hiLoadPromise = import("./hi").then((m) => {
      DICTS.hi = m.hi;
      return m.hi;
    });
  }
  return hiLoadPromise;
}

function readStoredLanguage(): Language {
  try {
    const raw = globalThis.localStorage?.getItem(LANGUAGE_STORAGE_KEY);
    return raw === "hi" ? "hi" : "en";
  } catch {
    return "en";
  }
}

export function getCurrentLanguage(): Language {
  if (typeof document !== "undefined") {
    const htmlLang = document.documentElement.lang;
    if (htmlLang === "hi" || htmlLang === "en") return htmlLang;
  }
  return readStoredLanguage();
}

export function getCurrentLocale(): string {
  return LOCALE_BY_LANGUAGE[getCurrentLanguage()];
}

export function translateFor(
  language: Language,
  key: TranslationKey,
  vars?: TranslationVars,
): string {
  const dict = DICTS[language] ?? DICTS.en!;
  const value = resolvePath(dict, key) ?? resolvePath(DICTS.en!, key) ?? key;
  return interpolate(value, vars);
}

export function tStandalone(key: TranslationKey, vars?: TranslationVars): string {
  return translateFor(getCurrentLanguage(), key, vars);
}

function hasApiErrorShape(
  error: unknown,
): error is { status: number; code?: string; message: string } {
  return (
    typeof error === "object" &&
    error !== null &&
    (error as { name?: unknown }).name === "ApiError" &&
    typeof (error as { status?: unknown }).status === "number" &&
    typeof (error as { message?: unknown }).message === "string"
  );
}

export function describeErrorFor(
  error: unknown,
  language: Language = getCurrentLanguage(),
): string {
  if (hasApiErrorShape(error)) {
    if (error.status === 403) return translateFor(language, "errors.forbidden");
    // In Hindi, translate known backend error codes first; in English, preserve detailed server messages.
    if (language === "hi" && error.code) {
      const codeMsg = resolvePath(DICTS.hi ?? DICTS.en!, `errors.codes.${error.code}`);
      if (codeMsg) return codeMsg;
    }
    if (error.message && !/^Request failed \(\d+\)$/.test(error.message)) {
      return error.message;
    }
    if (error.code) {
      const codeMsg = resolvePath(DICTS[language] ?? DICTS.en!, `errors.codes.${error.code}`);
      if (codeMsg) return codeMsg;
    }
    return translateFor(language, "errors.httpFallback", { status: error.status });
  }
  if (error instanceof TypeError) return translateFor(language, "errors.network");
  return translateFor(language, "errors.generic");
}

function lookupLabel(
  language: Language,
  prefix: "statuses" | "roles" | "orgKinds" | "siteKinds" | "activities" | "origins",
  raw: string | null | undefined,
): string {
  if (!raw) return translateFor(language, "common.noneDash");
  const normalized = raw.toLowerCase();
  const translated = resolvePath(DICTS[language] ?? DICTS.en!, `${prefix}.${normalized}`);
  if (translated) return translated;
  return raw.replaceAll("_", " ");
}

export interface I18nValue {
  language: Language;
  locale: string;
  setLanguage: (next: Language) => void;
  t: (key: TranslationKey, vars?: TranslationVars) => string;
  formatDate: (iso: string) => string;
  formatDateTime: (iso: string) => string;
  formatNumber: (value: number) => string;
  localizeStatus: (status: string) => string;
  localizeRole: (role: string) => string;
  localizeOrgKind: (kind: string) => string;
  localizeSiteKind: (kind: string) => string;
  localizeActivity: (activity: string) => string;
  localizeOrigin: (origin: string) => string;
  localizeMaterialName: (code: string | null | undefined, fallbackName?: string) => string;
  localizeMaterialNote: (cls: MaterialClass | undefined) => string | undefined;
  localizeError: (error: unknown) => string;
}

const I18nContext = createContext<I18nValue | null>(null);

export function I18nProvider({
  children,
  initialLanguage,
}: {
  children: ReactNode;
  initialLanguage?: Language;
}) {
  const [language, setLanguageState] = useState<Language>(
    () => initialLanguage ?? readStoredLanguage(),
  );
  const [hiRevision, setHiRevision] = useState(0);

  useEffect(() => {
    if (typeof document !== "undefined") {
      document.documentElement.lang = language;
    }
    if (language === "hi" && !DICTS.hi) {
      let active = true;
      void loadHindiDictionary().then(() => {
        if (active) setHiRevision((r) => r + 1);
      });
      return () => {
        active = false;
      };
    }
    return undefined;
  }, [language]);

  const setLanguage = useCallback((next: Language) => {
    if (typeof document !== "undefined") {
      document.documentElement.lang = next;
    }
    try {
      globalThis.localStorage?.setItem(LANGUAGE_STORAGE_KEY, next);
    } catch {
      /* ignore */
    }
    if (next === "hi" && !DICTS.hi) {
      void loadHindiDictionary().then(() => {
        setHiRevision((r) => r + 1);
      });
    }
    setLanguageState(next);
  }, []);

  const value = useMemo<I18nValue>(() => {
    const locale = LOCALE_BY_LANGUAGE[language];
    const t = (key: TranslationKey, vars?: TranslationVars) => translateFor(language, key, vars);
    const activeDict = DICTS[language] ?? DICTS.en!;
    return {
      language,
      locale,
      setLanguage,
      t,
      formatDate: (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(locale),
      formatDateTime: (iso: string) => new Date(iso).toLocaleString(locale),
      formatNumber: (v: number) => v.toLocaleString(locale),
      localizeStatus: (s: string) => lookupLabel(language, "statuses", s),
      localizeRole: (r: string) => lookupLabel(language, "roles", r),
      localizeOrgKind: (k: string) => lookupLabel(language, "orgKinds", k),
      localizeSiteKind: (k: string) => lookupLabel(language, "siteKinds", k),
      localizeActivity: (a: string) => lookupLabel(language, "activities", a),
      localizeOrigin: (o: string) => lookupLabel(language, "origins", o),
      localizeMaterialName: (code: string | null | undefined, fallbackName?: string) => {
        if (!code) return fallbackName ?? "";
        const translated = resolvePath(activeDict, `taxonomy.${code}.name`);
        if (translated) return translated;
        return fallbackName ?? code.replaceAll("_", " ");
      },
      localizeMaterialNote: (cls: MaterialClass | undefined) => {
        if (!cls) return undefined;
        const translated = resolvePath(activeDict, `taxonomy.${cls.code}.note`);
        if (translated !== undefined) return translated || undefined;
        return cls.note;
      },
      localizeError: (err: unknown) => describeErrorFor(err, language),
    };
    // `hiRevision` is read indirectly: it makes the context change once the Hindi strings finish loading.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [language, hiRevision, setLanguage]);

  return <I18nContext value={value}>{children}</I18nContext>;
}

const DEFAULT_VALUE: I18nValue = {
  language: "en",
  locale: "en-IN",
  setLanguage: () => undefined,
  t: (key, vars) => translateFor("en", key, vars),
  formatDate: (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN"),
  formatDateTime: (iso) => new Date(iso).toLocaleString("en-IN"),
  formatNumber: (v) => v.toLocaleString("en-IN"),
  localizeStatus: (s) => lookupLabel("en", "statuses", s),
  localizeRole: (r) => lookupLabel("en", "roles", r),
  localizeOrgKind: (k) => lookupLabel("en", "orgKinds", k),
  localizeSiteKind: (k) => lookupLabel("en", "siteKinds", k),
  localizeActivity: (a) => lookupLabel("en", "activities", a),
  localizeOrigin: (o) => lookupLabel("en", "origins", o),
  localizeMaterialName: (code, fallbackName) =>
    code
      ? (resolvePath(DICTS.en!, `taxonomy.${code}.name`) ??
        fallbackName ??
        code.replaceAll("_", " "))
      : (fallbackName ?? ""),
  localizeMaterialNote: (cls) =>
    cls ? resolvePath(DICTS.en!, `taxonomy.${cls.code}.note`) || cls.note : undefined,
  localizeError: (err) => describeErrorFor(err, "en"),
};

export function useI18n(): I18nValue {
  return useContext(I18nContext) ?? DEFAULT_VALUE;
}
