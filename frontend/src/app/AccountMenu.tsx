import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";

import { Button } from "../components/Button";
import { useLogout } from "../features/auth/queries";
import { useOrg } from "../features/organizations/OrgContext";
import { useI18n } from "../i18n/I18nProvider";

import styles from "./AccountMenu.module.css";

const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w.charAt(0).toUpperCase())
    .join("") || "?";

export function AccountMenu() {
  const { me, membership } = useOrg();
  const { t, localizeRole } = useI18n();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const logout = useLogout();
  const navigate = useNavigate();

  useEffect(() => {
    if (!open) return;
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent) {
        if (e.key === "Escape") {
          setOpen(false);
          triggerRef.current?.focus();
        }
      } else if (!ref.current?.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  const code = initials(me.user.display_name);

  return (
    <div ref={ref} className={styles.wrap}>
      <button
        ref={triggerRef}
        type="button"
        className={styles.trigger}
        aria-label={`${code} — ${me.user.display_name}`}
        title={me.user.display_name}
        aria-expanded={open}
        aria-haspopup="true"
        onClick={() => setOpen(!open)}
      >
        <span className={styles.avatar} aria-hidden="true">
          {code}
        </span>
      </button>
      {open ? (
        <div className={styles.menu} role="group" aria-label={t("nav.account")}>
          <p className={styles.who}>
            <strong>{me.user.display_name}</strong>
            <br />
            {me.user.email}
            <br />
            <span className={styles.meta}>{localizeRole(membership.role)}</span>
          </p>
          <Button
            variant="secondary"
            busy={logout.isPending}
            onClick={() =>
              logout.mutate(undefined, {
                onSettled: () => void navigate("/login", { replace: true }),
              })
            }
          >
            {t("nav.signOut")}
          </Button>
        </div>
      ) : null}
    </div>
  );
}
