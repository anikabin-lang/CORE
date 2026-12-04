import { useState } from "react";

import { Button } from "../../components/Button";
import { EmptyState } from "../../components/States";
import { Breadcrumbs, Loaded, PageHeader, Section } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { InvitationsTable } from "./InvitationsTable";
import { InviteForm } from "./InviteForm";
import { MembersTable } from "./MembersTable";
import { useInvitations, useMembers } from "./queries";

/** Members and invitations of the organisation. The route is for ``org_admin`` only. */
export function MembersPage() {
  const { orgId, organization } = useOrg();
  const members = useMembers(orgId);
  const invitations = useInvitations(orgId);
  const [inviting, setInviting] = useState(false);

  return (
    <>
      <Breadcrumbs items={[{ label: "Members" }]} />
      <PageHeader
        eyebrow={organization.name}
        title="Members"
        description="Who can work in this organisation, and with which role. Only organisation admins see this page."
        actions={
          inviting ? null : <Button onClick={() => setInviting(true)}>Invite someone</Button>
        }
      />
      {inviting ? <InviteForm onDone={() => setInviting(false)} /> : null}

      <Section
        title="Members"
        note="An organisation always keeps at least one active organisation admin. Revoked access cannot be restored here: invite the person again."
      >
        <Loaded query={members}>
          {(rows) =>
            rows.length === 0 ? <EmptyState title="No members" /> : <MembersTable members={rows} />
          }
        </Loaded>
      </Section>

      <Section
        title="Invitations"
        note="Invitation links are sent by e-mail only and are never shown here. Each link works once and expires."
      >
        <Loaded query={invitations}>
          {(rows) =>
            rows.length === 0 ? (
              <EmptyState title="No invitations yet">
                Invitations you send appear here with their status.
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
