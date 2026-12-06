import { useState } from "react";

import type { Role } from "../../api/types";
import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { DataTable } from "../../components/DataTable";
import { SelectField } from "../../components/Fields";
import { useToast } from "../../components/Toasts";
import { useI18n } from "../../i18n/I18nProvider";
import { ActionError } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import styles from "./members.module.css";
import { ROLES, useChangeRole, useRevokeMember, type Member } from "./queries";

type Mode = "idle" | "role" | "revoke";

/** Change role or revoke access, one row at a time. Revoked members have no actions. */
function MemberActions({ member, isSelf }: { member: Member; isSelf: boolean }) {
  const { orgId } = useOrg();
  const { t, localizeRole } = useI18n();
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
      toast.push(
        "info",
        t("members.roleChangedToast", { name, role: localizeRole(role).toLowerCase() }),
      );
      setMode("idle");
    } catch {
      // shown inline below
    }
  };

  const confirmRevoke = async () => {
    try {
      await revoke.mutateAsync(member.membership_id);
      toast.push("info", t("members.accessRevokedToast", { name }));
      setMode("idle");
    } catch {
      // shown inline below
    }
  };

  if (member.status === "revoked") {
    return <span aria-label={t("members.noActions")}>{t("common.noneDash")}</span>;
  }

  return (
    <div>
      {mode === "idle" ? (
        <div className={styles.rowActions}>
          <Button variant="secondary" onClick={() => setMode("role")}>
            {t("members.changeRoleBtn")}
            <span className="visually-hidden">{t("members.changeRoleOfSr", { name })}</span>
          </Button>
          <Button variant="danger" onClick={() => setMode("revoke")}>
            {t("members.revokeAccessBtn")}
            <span className="visually-hidden">{t("members.revokeAccessOfSr", { name })}</span>
          </Button>
        </div>
      ) : null}
      {mode === "role" ? (
        <div className={styles.rowActions}>
          <SelectField
            label={t("members.newRoleForLabel", { name })}
            value={role}
            onChange={(e) => setRole(e.target.value as Role)}
          >
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {localizeRole(r)}
              </option>
            ))}
          </SelectField>
          <Button
            busy={changeRole.isPending}
            disabled={role === member.role}
            onClick={() => void saveRole()}
          >
            {t("members.saveRoleBtn")}
          </Button>
          <Button variant="secondary" onClick={close}>
            {t("common.cancel")}
          </Button>
          {isSelf && member.role === "org_admin" && role !== "org_admin" ? (
            <p className={styles.warning}>{t("members.roleLossWarning")}</p>
          ) : null}
        </div>
      ) : null}
      {mode === "revoke" ? (
        <div className={styles.rowActions}>
          <p className={styles.warning}>
            {isSelf ? t("members.revokeSelfWarning") : t("members.revokeOtherWarning", { name })}
          </p>
          <Button variant="danger" busy={revoke.isPending} onClick={() => void confirmRevoke()}>
            {t("members.confirmRevokeBtn")}
          </Button>
          <Button variant="secondary" onClick={close}>
            {t("common.cancel")}
          </Button>
        </div>
      ) : null}
      <ActionError error={error} />
    </div>
  );
}

export function MembersTable({ members }: { members: Member[] }) {
  const { me } = useOrg();
  const { t, localizeRole, formatDateTime } = useI18n();
  return (
    <DataTable
      caption={t("members.sectionMembers")}
      rows={members}
      rowKey={(m) => m.membership_id}
      columns={[
        {
          header: t("members.nameCol"),
          cell: (m) => (
            <div className={styles.person}>
              <strong>
                {m.display_name || t("common.noneDash")}
                {m.user_id === me.user.id ? (
                  <span className={styles.you}>{t("members.youBadge")}</span>
                ) : null}
              </strong>
              <span>{m.email}</span>
            </div>
          ),
        },
        { header: t("members.roleLabel"), cell: (m) => localizeRole(m.role) },
        { header: t("members.statusCol"), cell: (m) => <StatusBadge status={m.status} /> },
        {
          header: t("members.addedCol"),
          cell: (m) => <span className={styles.mono}>{formatDateTime(m.created_at)}</span>,
        },
        {
          header: t("members.actionsCol"),
          cell: (m) => <MemberActions member={m} isSelf={m.user_id === me.user.id} />,
        },
      ]}
    />
  );
}
