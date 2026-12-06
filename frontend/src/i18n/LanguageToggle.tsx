import { useI18n } from "./I18nProvider";
import styles from "./LanguageToggle.module.css";

/**
 * Compact header language switch (`EN | हिन्दी`) with full keyboard and ARIA support.
 * Fits seamlessly inside both the workspace topbar and outside-workspace auth/public bars.
 */
export function LanguageToggle({ tone = "auto" }: { tone?: "auto" | "dark" }) {
  const { language, setLanguage, t } = useI18n();

  return (
    <div
      role="group"
      aria-label={t("i18n.switcherLabel")}
      className={`${styles.toggle} ${tone === "dark" ? styles.dark : ""}`}
    >
      <button
        type="button"
        aria-pressed={language === "en"}
        aria-label={t("i18n.switchToEnglish")}
        className={`${styles.option} ${language === "en" ? styles.active : ""}`}
        onClick={() => setLanguage("en")}
      >
        {t("i18n.english")}
      </button>
      <button
        type="button"
        aria-pressed={language === "hi"}
        aria-label={t("i18n.switchToHindi")}
        className={`${styles.option} ${language === "hi" ? styles.active : ""}`}
        onClick={() => setLanguage("hi")}
      >
        {t("i18n.hindi")}
      </button>
    </div>
  );
}
