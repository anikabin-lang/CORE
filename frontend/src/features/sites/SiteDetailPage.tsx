import { Link, useParams } from "react-router";

import { Badge } from "../../components/Badge";
import { label } from "../../lib/lifecycle";
import { can } from "../../lib/permissions";
import { dateTime } from "../common/format";
import { Breadcrumbs, Facts, Loaded, PageHeader, Section } from "../common/ui";
import { useLoads } from "../loads/queries";
import { LoadsTable } from "../loads/LoadsPage";
import { useOrg } from "../organizations/OrgContext";
import { ProjectsTable } from "../projects/ProjectsPage";
import { useProjects } from "../projects/queries";

import { useSite } from "./queries";

function SiteProjects({ siteId }: { siteId: string }) {
  const { orgId, membership } = useOrg();
  const projects = useProjects(orgId, { siteId });
  const canWrite = can(membership.role, "project.write");
  return (
    <Section
      title="Pre-demolition projects"
      note="Projects at this site; buildings and surveys sit under them."
    >
      {canWrite ? (
        <Link to={`../projects?site_id=${siteId}`}>Manage projects at this site</Link>
      ) : null}
      <ProjectsTable query={projects} />
    </Section>
  );
}

function SiteLoads({ siteId }: { siteId: string }) {
  const { orgId } = useOrg();
  const loads = useLoads(orgId, { siteId });
  return (
    <Section title="Incoming loads" note="Loads received at this site (post-demolition).">
      <Link to={`../loads?site_id=${siteId}`}>All loads at this site</Link>
      <LoadsTable query={loads} />
    </Section>
  );
}

export function SiteDetailPage() {
  const { orgId } = useOrg();
  const { siteId = "" } = useParams();
  const site = useSite(orgId, siteId);
  return (
    <Loaded query={site}>
      {(s) => (
        <>
          <Breadcrumbs
            items={[{ label: "Sites", to: `/orgs/${orgId}/sites` }, { label: s.name }]}
          />
          <PageHeader title={s.name} eyebrow="Site" badges={<Badge>{label(s.kind)}</Badge>} />
          <Facts
            rows={[
              ["Address", s.address],
              ["Latitude", s.latitude],
              ["Longitude", s.longitude],
              ["Created", dateTime(s.created_at)],
              ["Archived", s.archived_at ? dateTime(s.archived_at) : null],
            ]}
          />
          {s.kind !== "recovery_facility" ? <SiteProjects siteId={s.id} /> : null}
          {s.kind !== "demolition_site" ? <SiteLoads siteId={s.id} /> : null}
        </>
      )}
    </Loaded>
  );
}
