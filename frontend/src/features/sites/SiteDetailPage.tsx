import { Link, useParams } from "react-router";

import { Badge } from "../../components/Badge";
import { useI18n } from "../../i18n/I18nProvider";
import { can } from "../../lib/permissions";
import { Breadcrumbs, Facts, Loaded, PageHeader, Section } from "../common/ui";
import { useLoads } from "../loads/queries";
import { LoadsTable } from "../loads/LoadsPage";
import { useOrg } from "../organizations/OrgContext";
import { ProjectsTable } from "../projects/ProjectsPage";
import { useProjects } from "../projects/queries";

import { useSite } from "./queries";

function SiteProjects({ siteId }: { siteId: string }) {
  const { orgId, membership } = useOrg();
  const { t } = useI18n();
  const projects = useProjects(orgId, { siteId });
  const canWrite = can(membership.role, "project.write");
  return (
    <Section
      title={t("sites.preDemolitionProjectsTitle")}
      note={t("sites.preDemolitionProjectsNote")}
    >
      {canWrite ? (
        <Link to={`../projects?site_id=${siteId}`}>{t("sites.manageProjectsLink")}</Link>
      ) : null}
      <ProjectsTable query={projects} />
    </Section>
  );
}

function SiteLoads({ siteId }: { siteId: string }) {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const loads = useLoads(orgId, { siteId });
  return (
    <Section title={t("sites.incomingLoadsTitle")} note={t("sites.incomingLoadsNote")}>
      <Link to={`../loads?site_id=${siteId}`}>{t("sites.allLoadsLink")}</Link>
      <LoadsTable query={loads} />
    </Section>
  );
}

export function SiteDetailPage() {
  const { orgId } = useOrg();
  const { t, localizeSiteKind, formatDateTime } = useI18n();
  const { siteId = "" } = useParams();
  const site = useSite(orgId, siteId);
  return (
    <Loaded query={site}>
      {(s) => (
        <>
          <Breadcrumbs
            items={[{ label: t("sites.title"), to: `/orgs/${orgId}/sites` }, { label: s.name }]}
          />
          <PageHeader
            title={s.name}
            eyebrow={t("sites.eyebrowSingle")}
            badges={<Badge>{localizeSiteKind(s.kind)}</Badge>}
          />
          <Facts
            rows={[
              [t("sites.addressLabel"), s.address],
              [t("sites.latitudeLabel"), s.latitude],
              [t("sites.longitudeLabel"), s.longitude],
              [t("sites.createdLabel"), formatDateTime(s.created_at)],
              [t("sites.archivedLabel"), s.archived_at ? formatDateTime(s.archived_at) : null],
            ]}
          />
          {s.kind !== "recovery_facility" ? <SiteProjects siteId={s.id} /> : null}
          {s.kind !== "demolition_site" ? <SiteLoads siteId={s.id} /> : null}
        </>
      )}
    </Loaded>
  );
}
