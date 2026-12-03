export const dateTime = (iso: string): string => new Date(iso).toLocaleString("en-GB");
export const date = (iso: string): string =>
  new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB");
export const dash = (value: string | number | null | undefined): string =>
  value === null || value === undefined || value === "" ? "—" : String(value);

/** An optional text field: blank means "not given". */
export const blank = (value: string): string | null => (value.trim() === "" ? null : value.trim());
