import type { ReactNode } from "react";
import { Link } from "react-router";

import { Blueprint } from "../components/cinematic/Blueprint";
import { useI18n } from "../i18n/I18nProvider";
import { LanguageToggle } from "../i18n/LanguageToggle";

import { BrandMark } from "./BrandMark";
import styles from "./StatusScreen.module.css";

/** A full page for "not found", "no access" and failures: where you are and where to go. */
export function StatusScreen({
  code,
  title,
  children,
  actions,
}: {
  code: string;
  title: string;
  children: ReactNode;
  actions: ReactNode;
}) {
  const { t } = useI18n();
  return (
    <div className={styles.page}>
      <header className={styles.bar}>
        <Link to="/" aria-label={t("common.coreHome")}>
          <BrandMark />
          CORE
        </Link>
        <div style={{ marginLeft: "auto" }}>
          <LanguageToggle tone="dark" />
        </div>
      </header>
      <main className={styles.body}>
        <div>
          <p className={styles.code}>{code}</p>
          <h1>{title}</h1>
          <div className={styles.text}>{children}</div>
          <div className={styles.actions}>{actions}</div>
        </div>
        <Blueprint className={styles.drawing} />
      </main>
    </div>
  );
}
