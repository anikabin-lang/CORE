import { useEffect, useId, useRef, useState, type ReactNode } from "react";

import { Button } from "../../components/Button";
import { TextAreaField } from "../../components/Fields";
import { useToast } from "../../components/Toasts";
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
  const toast = useToast();
  const confirm = useConfirmItem(orgId, item.id);
  return (
    <ConfirmStep title="Confirm this item?" tone="primary">
      <p>
        A confirmed item counts in the survey&apos;s inventory. It can still be edited or withdrawn
        until the survey is completed.
      </p>
      <div className={styles.choiceBadges}>
        <Button
          busy={confirm.isPending}
          onClick={() =>
            confirm.mutate(undefined, {
              onSuccess: () => {
                toast.push("info", "Inventory item confirmed.");
                onClose();
              },
            })
          }
        >
          Confirm item
        </Button>
        <Button variant="secondary" onClick={onClose}>
          Cancel
        </Button>
      </div>
      <ActionError error={confirm.error} />
    </ConfirmStep>
  );
}

function WithdrawItem({ item, onClose }: { item: Item; onClose: () => void }) {
  const { orgId } = useOrg();
  const toast = useToast();
  const withdraw = useWithdrawItem(orgId, item.id);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | undefined>(undefined);
  const submit = () => {
    const text = reason.trim();
    if (text === "") return setError("Give a reason for withdrawing the item");
    if (text.length > 1000) return setError("At most 1000 characters");
    setError(undefined);
    withdraw.mutate(text, {
      onSuccess: () => {
        toast.push("info", "Inventory item withdrawn.");
        onClose();
      },
    });
  };
  return (
    <ConfirmStep title="Withdraw this item?" tone="danger">
      <p>
        Withdrawing is final. The item stays on record with your reason, and its detections are
        released so they can support another item.
      </p>
      <TextAreaField
        label="Reason"
        value={reason}
        error={error}
        maxLength={1000}
        onChange={(e) => setReason(e.target.value)}
      />
      <div className={styles.choiceBadges}>
        <Button variant="danger" busy={withdraw.isPending} onClick={submit}>
          Withdraw item
        </Button>
        <Button variant="secondary" onClick={onClose}>
          Cancel
        </Button>
      </div>
      <ActionError error={withdraw.error} />
    </ConfirmStep>
  );
}

/** Confirm (draft only) and withdraw (draft or confirmed), each behind a confirmation step. */
export function ItemActions({ item }: { item: Item }) {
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
      <div className={styles.choiceBadges} role="group" aria-label="Item actions">
        {item.status === "draft" ? (
          <Button
            id={`${ids}-confirm`}
            aria-expanded={open === "confirm"}
            onClick={() => setOpen("confirm")}
          >
            Confirm…
          </Button>
        ) : null}
        <Button
          id={`${ids}-withdraw`}
          variant="danger"
          aria-expanded={open === "withdraw"}
          onClick={() => setOpen("withdraw")}
        >
          Withdraw…
        </Button>
      </div>
      {open === "confirm" ? <ConfirmItem item={item} onClose={close} /> : null}
      {open === "withdraw" ? <WithdrawItem item={item} onClose={close} /> : null}
    </div>
  );
}
