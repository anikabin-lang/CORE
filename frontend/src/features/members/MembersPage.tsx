import { useState } from "react";

import { Button } from "../../components/Button";
import { EmptyState } from "../../components/States";
import { useI18n } from "../../i18n/I18nProvider";
import { Breadcrumbs, Loaded, PageHeader, Section } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { InvitationsTable } from "./InvitationsTable";
import { InviteForm } from "./InviteForm";
import { MembersTable } from "./MembersTable";
import { useInvitations, useMembers } from "./queries";

/** Members and invitations of the organisation. The route is for ``org_admin`` only. */
export function MembersPage() {
  const { orgId, organization } = useOrg();
  const { t } = useI18n();
  const members = useMembers(orgId);
  const invitations = useInvitations(orgId);
  const [inviting, setInviting] = useState(false);

  return (
    <>
      <Breadcrumbs items={[{ label: t("members.title") }]} />
      <PageHeader
        eyebrow={organization.name}
        title={t("members.title")}
        description={t("members.description")}
        actions={
          inviting ? null : (
            <Button onClick={() => setInviting(true)}>{t("members.inviteButton")}</Button>
          )
        }
      />
      {inviting ? <InviteForm onDone={() => setInviting(false)} /> : null}

      <Section title={t("members.sectionMembers")} note={t("members.sectionMembersNote")}>
        <Loaded query={members}>
          {(rows) =>
            rows.length === 0 ? (
              <EmptyState title={t("members.noMembers")} />
            ) : (
              <MembersTable members={rows} />
            )
          }
        </Loaded>
      </Section>

      <Section title={t("members.sectionInvitations")} note={t("members.sectionInvitationsNote")}>
        <Loaded query={invitations}>
          {(rows) =>
            rows.length === 0 ? (
              <EmptyState title={t("members.noInvitationsTitle")}>
                {t("members.noInvitationsBody")}
              </EmptyState>
            ) : (
              <InvitationsTable invitations={rows} />
            )
          }
        </Loaded>
      </Section>
    </>
  );
}
