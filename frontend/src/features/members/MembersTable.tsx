import { useState } from "react";

import type { Role } from "../../api/types";
import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { DataTable } from "../../components/DataTable";
import { SelectField } from "../../components/Fields";
import { useToast } from "../../components/Toasts";
import { dateTime } from "../common/format";
import { ActionError } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import styles from "./members.module.css";
import { ROLES, useChangeRole, useRevokeMember, type Member } from "./queries";
import { roleLabel } from "./roles";

type Mode = "idle" | "role" | "revoke";

/** Change role or revoke access, one row at a time. Revoked members have no actions. */
function MemberActions({ member, isSelf }: { member: Member; isSelf: boolean }) {
  const { orgId } = useOrg();
  const toast = useToast();
  const changeRole = useChangeRole(orgId);
  const revoke = useRevokeMember(orgId);
  const [mode, setMode] = useState<Mode>("idle");
  const [role, setRole] = useState<Role>(member.role);
  const name = member.display_name || member.email;
  const error = changeRole.error ?? revoke.error;

  const close = () => {
    setMode("idle");
    setRole(member.role);
    changeRole.reset();
    revoke.reset();
  };

  const saveRole = async () => {
    try {
      await changeRole.mutateAsync({ membershipId: member.membership_id, role });
      toast.push("info", `${name} is now ${roleLabel(role).toLowerCase()}.`);
      setMode("idle");
    } catch {
      // shown inline below
    }
  };

  const confirmRevoke = async () => {
    try {
      await revoke.mutateAsync(member.membership_id);
      toast.push("info", `${name} no longer has access.`);
      setMode("idle");
    } catch {
      // shown inline below
    }
  };

  if (member.status === "revoked") return <span aria-label="No actions">—</span>;

  return (
    <div>
      {mode === "idle" ? (
        <div className={styles.rowActions}>
          <Button variant="secondary" onClick={() => setMode("role")}>
            Change role<span className="visually-hidden"> of {name}</span>
          </Button>
          <Button variant="danger" onClick={() => setMode("revoke")}>
            Revoke access<span className="visually-hidden"> of {name}</span>
          </Button>
        </div>
      ) : null}
      {mode === "role" ? (
        <div className={styles.rowActions}>
          <SelectField
            label={`New role for ${name}`}
            value={role}
            onChange={(e) => setRole(e.target.value as Role)}
          >
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {roleLabel(r)}
              </option>
            ))}
          </SelectField>
          <Button
            busy={changeRole.isPending}
            disabled={role === member.role}
            onClick={() => void saveRole()}
          >
            Save role
          </Button>
          <Button variant="secondary" onClick={close}>
            Cancel
          </Button>
          {isSelf && member.role === "org_admin" && role !== "org_admin" ? (
            <p className={styles.warning}>You will lose access to member management.</p>
          ) : null}
        </div>
      ) : null}
      {mode === "revoke" ? (
        <div className={styles.rowActions}>
          <p className={styles.warning}>
            {isSelf
              ? "Revoke your own access? You will be signed out of this organisation."
              : `Revoke ${name}'s access? Only a new invitation can restore it.`}
          </p>
          <Button variant="danger" busy={revoke.isPending} onClick={() => void confirmRevoke()}>
            Confirm revoke
          </Button>
          <Button variant="secondary" onClick={close}>
            Cancel
          </Button>
        </div>
      ) : null}
      <ActionError error={error} />
    </div>
  );
}

export function MembersTable({ members }: { members: Member[] }) {
  const { me } = useOrg();
  return (
    <DataTable
      caption="Members"
      rows={members}
      rowKey={(m) => m.membership_id}
      columns={[
        {
          header: "Name",
          cell: (m) => (
            <div className={styles.person}>
              <strong>
                {m.display_name || "—"}
                {m.user_id === me.user.id ? <span className={styles.you}>You</span> : null}
              </strong>
              <span>{m.email}</span>
            </div>
          ),
        },
        { header: "Role", cell: (m) => roleLabel(m.role) },
        { header: "Status", cell: (m) => <StatusBadge status={m.status} /> },
        {
          header: "Added",
          cell: (m) => <span className={styles.mono}>{dateTime(m.created_at)}</span>,
        },
        {
          header: "Actions",
          cell: (m) => <MemberActions member={m} isSelf={m.user_id === me.user.id} />,
        },
      ]}
    />
  );
}
