import { useCallback, useLayoutEffect, useState } from "react";

/** The workspace's look (D-041): Corbel's light or dark theme in one of its four palettes. */
export type Theme = "light" | "dark";
export type Palette = "pastel" | "mono" | "ocean" | "sage";

export const PALETTES: { id: Palette; label: string; swatch: string[] }[] = [
  { id: "pastel", label: "Pastel", swatch: ["#a9d2f1", "#a7e1ca", "#f1e08f", "#f6b4a3"] },
  { id: "mono", label: "Mono", swatch: ["#121212", "#ffffff", "#e2e2de", "#a6a6a1"] },
  { id: "ocean", label: "Ocean", swatch: ["#173f5f", "#9fcbef", "#9fdce0", "#8fc6d6"] },
  { id: "sage", label: "Sage", swatch: ["#234a3a", "#bfe0c4", "#ece2a8", "#e9c9a7"] },
];

const THEME_KEY = "core.workspace.theme";
const PALETTE_KEY = "core.workspace.palette";

function read<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const v = window.localStorage.getItem(key);
    return allowed.find((a) => a === v) ?? fallback;
  } catch {
    return fallback;
  }
}

function write(key: string, value: string) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* private mode: the choice lasts for this visit only */
  }
}

function unmark() {
  const html = document.documentElement;
  delete html.dataset.ws;
  delete html.dataset.theme;
  delete html.dataset.palette;
}

/**
 * For pages outside the workspace (landing, login, invitations): index.html may have marked
 * <html> before paint on the way to a workspace address that then redirected here.
 */
export function useOutsideWorkspace() {
  useLayoutEffect(unmark, []);
}

/**
 * Marks <html> as the workspace while the Shell is mounted, with the chosen theme and palette.
 * The choice is kept on this device; it opens in pastel light.
 */
export function useAppearance() {
  const [theme, setThemeState] = useState<Theme>(() =>
    read(THEME_KEY, ["light", "dark"] as const, "light"),
  );
  const [palette, setPaletteState] = useState<Palette>(() =>
    read(
      PALETTE_KEY,
      PALETTES.map((p) => p.id),
      "pastel",
    ),
  );

  useLayoutEffect(() => {
    const html = document.documentElement;
    html.dataset.ws = "";
    html.dataset.theme = theme;
    html.dataset.palette = palette;
  }, [theme, palette]);

  useLayoutEffect(() => unmark, []);

  const setTheme = useCallback((t: Theme) => {
    setThemeState(t);
    write(THEME_KEY, t);
  }, []);
  const setPalette = useCallback((p: Palette) => {
    setPaletteState(p);
    write(PALETTE_KEY, p);
  }, []);

  return { theme, palette, setTheme, setPalette };
}
