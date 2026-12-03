import type { ButtonHTMLAttributes } from "react";

import styles from "./Button.module.css";

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "danger";
  busy?: boolean;
}

export function Button({ variant = "primary", busy = false, disabled, className, ...rest }: Props) {
  return (
    <button
      {...rest}
      type={rest.type ?? "button"}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={[styles.button, styles[variant], className].filter(Boolean).join(" ")}
    />
  );
}
