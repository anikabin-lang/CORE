import { useState } from "react";

import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { DataTable } from "../../components/DataTable";
import { useToast } from "../../components/Toasts";
import { dateTime } from "../common/format";
import { ActionError } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import styles from "./members.module.css";
import { invitationStatus, useRevokeInvitation, type Invitation } from "./queries";
import { roleLabel } from "./roles";

/** Open and expired invitations can be revoked; accepted and revoked ones are final. */
function RevokeInvitation({ invitation }: { invitation: Invitation }) {
  const { orgId } = useOrg();
  const toast = useToast();
  const revoke = useRevokeInvitation(orgId);
  const [confirming, setConfirming] = useState(false);

  const confirm = async () => {
    try {
      await revoke.mutateAsync(invitation.id);
      toast.push("info", `Invitation for ${invitation.email} revoked.`);
      setConfirming(false);
    } catch {
      // shown inline below
    }
  };

  return (
    <div>
      {confirming ? (
        <div className={styles.rowActions}>
          <p className={styles.warning}>The link stops working immediately.</p>
          <Button variant="danger" busy={revoke.isPending} onClick={() => void confirm()}>
            Confirm revoke
          </Button>
          <Button
            variant="secondary"
            onClick={() => {
              setConfirming(false);
              revoke.reset();
            }}
          >
            Cancel
          </Button>
        </div>
      ) : (
        <Button variant="secondary" onClick={() => setConfirming(true)}>
          Revoke<span className="visually-hidden"> invitation for {invitation.email}</span>
        </Button>
      )}
      <ActionError error={revoke.error} />
    </div>
  );
}

export function InvitationsTable({ invitations }: { invitations: Invitation[] }) {
  const now = new Date();
  return (
    <DataTable
      caption="Invitations"
      rows={invitations}
      rowKey={(i) => i.id}
      columns={[
        { header: "Email", cell: (i) => i.email },
        { header: "Role", cell: (i) => roleLabel(i.role) },
        { header: "Status", cell: (i) => <StatusBadge status={invitationStatus(i, now)} /> },
        {
          header: "Sent",
          cell: (i) => <span className={styles.mono}>{dateTime(i.created_at)}</span>,
        },
        {
          header: "Expires",
          cell: (i) => <span className={styles.mono}>{dateTime(i.expires_at)}</span>,
        },
        {
          header: "Actions",
          cell: (i) => {
            const status = invitationStatus(i, now);
            return status === "open" || status === "expired" ? (
              <RevokeInvitation invitation={i} />
            ) : (
              <span aria-label="No actions">—</span>
            );
          },
        },
      ]}
    />
  );
}
