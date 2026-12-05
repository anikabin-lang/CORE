import type { ReactNode } from "react";
import { Link } from "react-router";

import { Blueprint } from "../components/cinematic/Blueprint";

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
  return (
    <div className={styles.page}>
      <header className={styles.bar}>
        <Link to="/" aria-label="CORE home">
          <BrandMark />
          CORE
        </Link>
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
