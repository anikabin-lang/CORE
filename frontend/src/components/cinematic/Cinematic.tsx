import type { ElementType, ReactNode } from "react";
import { Link, type LinkProps } from "react-router";

import styles from "./Cinematic.module.css";

/** Root class that scopes the cinematic dark tokens (see Cinematic.module.css). */
export const cinematicTheme = styles.theme;

export function Eyebrow({ children }: { children: ReactNode }) {
  return <p className={styles.eyebrow}>{children}</p>;
}

export function DisplayHeading({
  as: Tag = "h2",
  children,
  id,
}: {
  as?: ElementType;
  children: ReactNode;
  id?: string;
}) {
  return (
    <Tag id={id} className={styles.display}>
      {children}
    </Tag>
  );
}

export function Lede({ children }: { children: ReactNode }) {
  return <p className={styles.lede}>{children}</p>;
}

/** Marks scanning visuals as an illustration, never as output of a real model. */
export function DemoLabel({ children }: { children: ReactNode }) {
  return <span className={styles.demo}>{children}</span>;
}

export function CategoryKey({
  items,
  label,
}: {
  items: readonly { id: string; label: string; colour: string }[];
  label: string;
}) {
  return (
    <ul className={styles.key} aria-label={label}>
      {items.map((c) => (
        <li key={c.id}>
          <span className={styles.swatch} style={{ ["--swatch" as string]: c.colour }} />
          {c.label}
        </li>
      ))}
    </ul>
  );
}

export function CinematicLink({ ghost, className, ...rest }: LinkProps & { ghost?: boolean }) {
  return (
    <Link
      {...rest}
      className={[styles.cta, ghost ? styles.ghost : "", className].filter(Boolean).join(" ")}
    />
  );
}
