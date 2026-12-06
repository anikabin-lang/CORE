import { getCurrentLocale } from "../../i18n/I18nProvider";

export const dateTime = (iso: string): string => new Date(iso).toLocaleString(getCurrentLocale());
export const date = (iso: string): string =>
  new Date(`${iso}T00:00:00`).toLocaleDateString(getCurrentLocale());
export const number = (value: number): string => value.toLocaleString(getCurrentLocale());
export const dash = (value: string | number | null | undefined): string =>
  value === null || value === undefined || value === "" ? "—" : String(value);

/** Formats a millisecond offset/duration as `mm:ss` for video badges and timelines. */
export function formatTimestampMs(ms: number | null | undefined): string | null {
  if (ms === null || ms === undefined || ms < 0 || !Number.isFinite(ms)) return null;
  const totalS = Math.round(ms / 1000);
  return `${String(Math.floor(totalS / 60)).padStart(2, "0")}:${String(totalS % 60).padStart(2, "0")}`;
}

/** An optional text field: blank means "not given". */
export const blank = (value: string): string | null => (value.trim() === "" ? null : value.trim());
