import { useState } from "react";

import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { DataTable } from "../../components/DataTable";
import { useToast } from "../../components/Toasts";
import { useI18n } from "../../i18n/I18nProvider";
import { ActionError } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import styles from "./members.module.css";
import { invitationStatus, useRevokeInvitation, type Invitation } from "./queries";

/** Open and expired invitations can be revoked; accepted and revoked ones are final. */
function RevokeInvitation({ invitation }: { invitation: Invitation }) {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const toast = useToast();
  const revoke = useRevokeInvitation(orgId);
  const [confirming, setConfirming] = useState(false);

  const confirm = async () => {
    try {
      await revoke.mutateAsync(invitation.id);
      toast.push("info", t("members.inviteRevokedToast", { email: invitation.email }));
      setConfirming(false);
    } catch {
      // shown inline below
    }
  };

  return (
    <div>
      {confirming ? (
        <div className={styles.rowActions}>
          <p className={styles.warning}>{t("members.inviteLinkStopsNote")}</p>
          <Button variant="danger" busy={revoke.isPending} onClick={() => void confirm()}>
            {t("members.confirmRevokeBtn")}
          </Button>
          <Button
            variant="secondary"
            onClick={() => {
              setConfirming(false);
              revoke.reset();
            }}
          >
            {t("common.cancel")}
          </Button>
        </div>
      ) : (
        <Button variant="secondary" onClick={() => setConfirming(true)}>
          {t("members.revokeButton")}
          <span className="visually-hidden">
            {t("members.revokeInviteSr", { email: invitation.email })}
          </span>
        </Button>
      )}
      <ActionError error={revoke.error} />
    </div>
  );
}

export function InvitationsTable({ invitations }: { invitations: Invitation[] }) {
  const { t, localizeRole, formatDateTime } = useI18n();
  const now = new Date();
  return (
    <DataTable
      caption={t("members.sectionInvitations")}
      rows={invitations}
      rowKey={(i) => i.id}
      columns={[
        { header: t("members.emailShort"), cell: (i) => i.email },
        { header: t("members.roleLabel"), cell: (i) => localizeRole(i.role) },
        {
          header: t("members.statusCol"),
          cell: (i) => <StatusBadge status={invitationStatus(i, now)} />,
        },
        {
          header: t("members.sentCol"),
          cell: (i) => <span className={styles.mono}>{formatDateTime(i.created_at)}</span>,
        },
        {
          header: t("members.expiresCol"),
          cell: (i) => <span className={styles.mono}>{formatDateTime(i.expires_at)}</span>,
        },
        {
          header: t("members.actionsCol"),
          cell: (i) => {
            const status = invitationStatus(i, now);
            return status === "open" || status === "expired" ? (
              <RevokeInvitation invitation={i} />
            ) : (
              <span aria-label={t("members.noActions")}>{t("common.noneDash")}</span>
            );
          },
        },
      ]}
    />
  );
}
