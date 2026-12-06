import { Link, useParams } from "react-router";

import { Badge, StatusBadge } from "../../components/Badge";
import { useI18n } from "../../i18n/I18nProvider";
import { Breadcrumbs, Facts, Loaded, PageHeader, PagedTable, Section } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";
import { useSurveys } from "../surveys/queries";

import { useBuilding, useProject } from "./queries";

const KNOWN_USES = [
  "residential",
  "commercial",
  "industrial",
  "institutional",
  "mixed",
  "other",
] as const;

export function BuildingDetailPage() {
  const { orgId } = useOrg();
  const { t, formatDate } = useI18n();
  const { buildingId = "" } = useParams();
  const building = useBuilding(orgId, buildingId);
  const project = useProject(orgId, building.data?.project_id ?? "");
  const surveys = useSurveys(orgId, buildingId);
  const buildingUseLabel = (useType: string) =>
    (KNOWN_USES as readonly string[]).includes(useType)
      ? t(`projects.buildingUses.${useType as (typeof KNOWN_USES)[number]}`)
      : useType;

  return (
    <Loaded query={building}>
      {(b) => (
        <>
          <Breadcrumbs
            items={[
              { label: t("projects.title"), to: `/orgs/${orgId}/projects` },
              {
                label: project.data?.name ?? t("projects.projectCol"),
                to: `/orgs/${orgId}/projects/${b.project_id}`,
              },
              { label: b.name },
            ]}
          />
          <PageHeader
            title={b.name}
            eyebrow={t("projects.buildingEyebrow")}
            badges={b.use_type ? <Badge>{buildingUseLabel(b.use_type)}</Badge> : null}
          />
          <Facts
            rows={[
              [t("projects.addressOrRefLabel"), b.address_or_reference],
              [t("projects.storeysLabel"), b.storeys],
              [t("projects.yearBuiltLabel"), b.year_built],
              [t("projects.gfaLabel"), b.gross_floor_area_m2],
              [t("projects.notesLabel"), b.notes],
              [
                t("projects.buildingArchivedLabel"),
                b.archived_at ? formatDate(b.archived_at.slice(0, 10)) : null,
              ],
            ]}
          />
          <Section title={t("projects.surveysTitle")}>
            <p>{t("projects.surveysDeferredNote")}</p>
            <PagedTable
              query={surveys}
              caption={t("projects.surveysTitle")}
              rowKey={(s) => s.id}
              empty={{
                title: t("projects.noSurveysTitle"),
                text: t("projects.noSurveysText"),
              }}
              columns={[
                {
                  header: t("projects.surveyCol"),
                  cell: (s) => (
                    <Link to={`/orgs/${orgId}/surveys/${s.id}`}>
                      {s.started_on ? formatDate(s.started_on) : t("projects.surveyCol")}
                    </Link>
                  ),
                },
                {
                  header: t("projects.surveyorLabel"),
                  cell: (s) => s.surveyor_name ?? t("common.noneDash"),
                },
                { header: t("common.statusLabel"), cell: (s) => <StatusBadge status={s.status} /> },
              ]}
            />
          </Section>
        </>
      )}
    </Loaded>
  );
}
