import { useParams } from "react-router";

import { Badge } from "../../components/Badge";
import { useI18n } from "../../i18n/I18nProvider";
import { nextStates, SURVEY, SURVEY_ACCEPTS_INSPECTIONS } from "../../lib/lifecycle";
import { can } from "../../lib/permissions";
import { StatusActions } from "../common/StatusActions";
import { Breadcrumbs, Facts, Loaded, PageHeader, Section } from "../common/ui";
import { InspectionsSection } from "../inspections/InspectionsSection";
import { SurveyInventorySection } from "../inventory/SurveyInventorySection";
import { useOrg } from "../organizations/OrgContext";
import { useBuilding, useProject } from "../projects/queries";

import { useSetSurveyStatus, useSurvey, type SurveyStatus } from "./queries";

export function SurveyDetailPage() {
  const { orgId, membership } = useOrg();
  const { t, localizeStatus, formatDate, formatDateTime } = useI18n();
  const { surveyId = "" } = useParams();
  const survey = useSurvey(orgId, surveyId);
  const project = useProject(orgId, survey.data?.project_id ?? "");
  const building = useBuilding(orgId, survey.data?.building_id ?? "");
  const setStatus = useSetSurveyStatus(orgId, surveyId);
  const canWrite = can(membership.role, "project.write");

  return (
    <Loaded query={survey}>
      {(s) => (
        <>
          <Breadcrumbs
            items={[
              { label: t("projects.title"), to: `/orgs/${orgId}/projects` },
              {
                label: project.data?.name ?? t("projects.projectCol"),
                to: `/orgs/${orgId}/projects/${s.project_id}`,
              },
              {
                label: building.data?.name ?? t("projects.buildingCol"),
                to: `/orgs/${orgId}/buildings/${s.building_id}`,
              },
              { label: t("projects.surveyCol") },
            ]}
          />
          <PageHeader
            title={t("projects.surveyPageTitle")}
            badges={<Badge>{localizeStatus(s.status)}</Badge>}
          />
          <Facts
            rows={[
              [t("projects.surveyorLabel"), s.surveyor_name],
              [t("projects.startedOnLabel"), s.started_on ? formatDate(s.started_on) : null],
              [t("projects.completedOnLabel"), s.completed_on ? formatDate(s.completed_on) : null],
              [t("projects.summaryLabel"), s.summary],
              [t("projects.updatedCol"), formatDateTime(s.updated_at)],
            ]}
          />
          {canWrite && nextStates(SURVEY, s.status).length > 0 ? (
            <Section title={t("common.statusLabel")}>
              <StatusActions
                states={nextStates(SURVEY, s.status)}
                onMove={(next) => setStatus.mutate({ status: next as SurveyStatus })}
                busy={setStatus.isPending}
                error={setStatus.error}
                variant={() => "secondary"}
              />
            </Section>
          ) : null}
          <InspectionsSection
            parent={{ surveyId: s.id }}
            accepts={SURVEY_ACCEPTS_INSPECTIONS.includes(s.status)}
            stateLabel={localizeStatus(s.status)}
          />
          <SurveyInventorySection survey={s} />
        </>
      )}
    </Loaded>
  );
}
