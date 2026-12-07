import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useLocation } from "react-router";
import { Check, CirclePlay, Moon, Palette as PaletteIcon, Sun } from "lucide-react";

import { useOrg } from "../features/organizations/OrgContext";
import { useI18n, type TranslationKey } from "../i18n/I18nProvider";
import { LanguageToggle } from "../i18n/LanguageToggle";

import { AccountMenu } from "./AccountMenu";
import { PALETTES, useAppearance, type Palette } from "./appearance";
import { BrandMark } from "./BrandMark";
import { visibleNav } from "./navigation";
import { OrgSwitcher } from "./OrgSwitcher";
import { PillTabs, type Tab } from "./PillTabs";
import styles from "./Shell.module.css";

const PALETTE_KEYS: Record<Palette, TranslationKey> = {
  pastel: "nav.palettePastel",
  mono: "nav.paletteMono",
  ocean: "nav.paletteOcean",
  sage: "nav.paletteSage",
};

/**
 * The workspace frame (D-041), in Corbel's style: a soft colour mesh behind glass panes; a top
 * bar with the CORE mark and the organisation, the ink tabs that navigate it, and the account;
 * and a dark dock for the tools (the CORE story, colour, theme), at the left edge on wide
 * screens and along the bottom on phones.
 */
export function Shell({ children }: { children: ReactNode }) {
  const { orgId, membership, organization } = useOrg();
  const { pathname } = useLocation();
  const section = pathname.split("/")[3] ?? "";
  const { theme, palette, setTheme, setPalette } = useAppearance();
  const { t, localizeOrgKind, localizeRole } = useI18n();

  const tabs: Tab[] = visibleNav(membership.role).map((item) => ({
    id: item.to || "home",
    to: `/orgs/${orgId}${item.to ? `/${item.to}` : ""}`,
    label: t(item.labelKey),
    title: t(item.hintKey),
    state: section === item.to ? "page" : item.also?.includes(section) ? "related" : null,
  }));

  return (
    <div className={styles.shell}>
      <div className={styles.mesh} aria-hidden="true">
        <i />
        <i />
        <i />
      </div>
      <a href="#main" className={styles.skip}>
        {t("common.skipToContent")}
      </a>

      <header className={styles.topbar}>
        <div className={styles.brand}>
          {/* the mark leads home to the landing page; the dashboard is the first tab */}
          <Link to="/overview" className={styles.mark} aria-label={t("common.coreHome")}>
            <BrandMark size={24} />
          </Link>
          <span className={styles.brandText}>
            <OrgSwitcher />
            <small>
              {localizeOrgKind(organization.kind)} · {localizeRole(membership.role)}
            </small>
          </span>
        </div>
        <div className={styles.tabs}>
          <PillTabs label={t("nav.navLabel", { org: organization.name })} tabs={tabs} />
        </div>
        <div className={styles.account}>
          <LanguageToggle />
          <AccountMenu />
        </div>
      </header>

      <main id="main" className={styles.main} tabIndex={-1}>
        <div className={styles.content}>{children}</div>
      </main>

      <Dock
        theme={theme}
        palette={palette}
        onTheme={() => setTheme(theme === "dark" ? "light" : "dark")}
        onPalette={setPalette}
      />
    </div>
  );
}

function Dock({
  theme,
  palette,
  onTheme,
  onPalette,
}: {
  theme: "light" | "dark";
  palette: Palette;
  onTheme: () => void;
  onPalette: (p: Palette) => void;
}) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const radios = useRef<(HTMLButtonElement | null)[]>([]);

  useEffect(() => {
    if (!open) return;
    radios.current[PALETTES.findIndex((p) => p.id === palette)]?.focus();
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent) {
        if (e.key !== "Escape") return;
        setOpen(false);
        trigger.current?.focus();
        return;
      }
      if (!wrap.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", close);
    };
    // focus the chosen palette only when the picker opens
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const onKey = (i: number) => (e: React.KeyboardEvent<HTMLButtonElement>) => {
    const d =
      e.key === "ArrowRight" || e.key === "ArrowDown"
        ? 1
        : e.key === "ArrowLeft" || e.key === "ArrowUp"
          ? -1
          : 0;
    if (!d) return;
    e.preventDefault();
    const n = (i + d + PALETTES.length) % PALETTES.length;
    onPalette(PALETTES[n]!.id);
    radios.current[n]?.focus();
  };

  return (
    <aside className={styles.dockWrap} aria-label={t("nav.dockAria")}>
      <div className={styles.dock} ref={wrap}>
        <Link to="/overview" className={styles.dockBtn}>
          <CirclePlay size={18} aria-hidden="true" />
          <span className={styles.tip}>{t("nav.dockStoryTooltip")}</span>
        </Link>
        <span className={styles.rule} aria-hidden="true" />
        <button
          ref={trigger}
          type="button"
          className={styles.dockBtn}
          aria-expanded={open}
          aria-haspopup="dialog"
          onClick={() => setOpen((o) => !o)}
        >
          <PaletteIcon size={18} aria-hidden="true" />
          <span className={styles.tip}>{t("nav.dockPaletteLabel")}</span>
        </button>
        <button type="button" className={styles.dockBtn} onClick={onTheme}>
          <span key={theme} className={styles.swap}>
            {theme === "dark" ? (
              <Sun size={18} aria-hidden="true" />
            ) : (
              <Moon size={18} aria-hidden="true" />
            )}
          </span>
          <span className={styles.tip}>
            {theme === "dark" ? t("nav.dockThemeLight") : t("nav.dockThemeDark")}
          </span>
        </button>

        {open ? (
          <div className={styles.popover} role="dialog" aria-label={t("nav.dockPaletteLabel")}>
            <p className={styles.popTitle}>{t("nav.dockPaletteLabel")}</p>
            <p className={styles.popNote}>{t("nav.dockPaletteNote")}</p>
            <div
              role="radiogroup"
              aria-label={t("nav.dockPaletteAria")}
              className={styles.palettes}
            >
              {PALETTES.map((p, i) => {
                const on = p.id === palette;
                return (
                  <button
                    key={p.id}
                    ref={(el) => {
                      radios.current[i] = el;
                    }}
                    type="button"
                    role="radio"
                    aria-checked={on}
                    tabIndex={on ? 0 : -1}
                    onClick={() => onPalette(p.id)}
                    onKeyDown={onKey(i)}
                    className={styles.paletteOpt}
                  >
                    <span className={styles.swatch} aria-hidden="true">
                      {p.swatch.map((c) => (
                        <i key={c} style={{ background: c }} />
                      ))}
                    </span>
                    {t(PALETTE_KEYS[p.id])}
                    {on ? (
                      <span className={styles.tick} aria-hidden="true">
                        <Check size={11} strokeWidth={3} />
                      </span>
                    ) : null}
                  </button>
                );
              })}
            </div>
          </div>
        ) : null}
      </div>
    </aside>
  );
}
