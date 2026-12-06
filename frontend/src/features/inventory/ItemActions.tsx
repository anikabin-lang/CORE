import { useEffect, useId, useRef, useState, type ReactNode } from "react";

import { Button } from "../../components/Button";
import { TextAreaField } from "../../components/Fields";
import { useToast } from "../../components/Toasts";
import { useI18n } from "../../i18n/I18nProvider";
import { ActionError } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import styles from "./inventory.module.css";
import { useConfirmItem, useWithdrawItem, type Item } from "./queries";

/**
 * An inline confirmation step (jsdom has no ``<dialog>.showModal``, and an inline step
 * keeps the page's context visible). Focus moves to it when it opens and back to the
 * button that opened it when it closes.
 */
function ConfirmStep({
  title,
  tone,
  children,
}: {
  title: string;
  tone: "primary" | "danger";
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const heading = useId();
  useEffect(() => ref.current?.focus(), []);
  return (
    <div
      ref={ref}
      tabIndex={-1}
      role="group"
      aria-labelledby={heading}
      className={`${styles.confirmStep} ${tone === "danger" ? styles.danger : ""}`}
    >
      <h3 id={heading}>{title}</h3>
      {children}
    </div>
  );
}

function ConfirmItem({ item, onClose }: { item: Item; onClose: () => void }) {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const toast = useToast();
  const confirm = useConfirmItem(orgId, item.id);
  return (
    <ConfirmStep title={t("inventory.confirmDialogTitle")} tone="primary">
      <p>{t("inventory.confirmDialogBody")}</p>
      <div className={styles.choiceBadges}>
        <Button
          busy={confirm.isPending}
          onClick={() =>
            confirm.mutate(undefined, {
              onSuccess: () => {
                toast.push("info", t("inventory.confirmedToast"));
                onClose();
              },
            })
          }
        >
          {t("inventory.confirmItemBtn")}
        </Button>
        <Button variant="secondary" onClick={onClose}>
          {t("common.cancel")}
        </Button>
      </div>
      <ActionError error={confirm.error} />
    </ConfirmStep>
  );
}

function WithdrawItem({ item, onClose }: { item: Item; onClose: () => void }) {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const toast = useToast();
  const withdraw = useWithdrawItem(orgId, item.id);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | undefined>(undefined);
  const submit = () => {
    const text = reason.trim();
    if (text === "") return setError(t("inventory.withdrawReasonRequired"));
    if (text.length > 1000) return setError(t("common.maxChars", { max: 1000 }));
    setError(undefined);
    withdraw.mutate(text, {
      onSuccess: () => {
        toast.push("info", t("inventory.withdrawnToast"));
        onClose();
      },
    });
  };
  return (
    <ConfirmStep title={t("inventory.withdrawDialogTitle")} tone="danger">
      <p>{t("inventory.withdrawDialogBody")}</p>
      <TextAreaField
        label={t("inventory.withdrawReasonLabelShort")}
        value={reason}
        error={error}
        maxLength={1000}
        onChange={(e) => setReason(e.target.value)}
      />
      <div className={styles.choiceBadges}>
        <Button variant="danger" busy={withdraw.isPending} onClick={submit}>
          {t("inventory.withdrawItemBtn")}
        </Button>
        <Button variant="secondary" onClick={onClose}>
          {t("common.cancel")}
        </Button>
      </div>
      <ActionError error={withdraw.error} />
    </ConfirmStep>
  );
}

/** Confirm (draft only) and withdraw (draft or confirmed), each behind a confirmation step. */
export function ItemActions({ item }: { item: Item }) {
  const { t } = useI18n();
  const [open, setOpen] = useState<"confirm" | "withdraw" | null>(null);
  const ids = useId();
  if (item.status === "withdrawn") return null;
  const close = () => {
    const back = `${ids}-${open ?? ""}`;
    setOpen(null);
    requestAnimationFrame(() => {
      // After a decision the button may be gone (confirmed, withdrawn): go to the page title.
      const target = document.getElementById(back) ?? document.querySelector<HTMLElement>("h1");
      if (target?.tagName === "H1") target.setAttribute("tabindex", "-1");
      target?.focus();
    });
  };
  return (
    <div>
      <div className={styles.choiceBadges} role="group" aria-label={t("inventory.itemActionsAria")}>
        {item.status === "draft" ? (
          <Button
            id={`${ids}-confirm`}
            aria-expanded={open === "confirm"}
            onClick={() => setOpen("confirm")}
          >
            {t("inventory.confirmEllipsis")}
          </Button>
        ) : null}
        <Button
          id={`${ids}-withdraw`}
          variant="danger"
          aria-expanded={open === "withdraw"}
          onClick={() => setOpen("withdraw")}
        >
          {t("inventory.withdrawEllipsis")}
        </Button>
      </div>
      {open === "confirm" ? <ConfirmItem item={item} onClose={close} /> : null}
      {open === "withdraw" ? <WithdrawItem item={item} onClose={close} /> : null}
    </div>
  );
}
