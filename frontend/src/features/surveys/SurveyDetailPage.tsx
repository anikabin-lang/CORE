import { useParams } from "react-router";

import { Badge } from "../../components/Badge";
import { label, nextStates, SURVEY, SURVEY_ACCEPTS_INSPECTIONS } from "../../lib/lifecycle";
import { can } from "../../lib/permissions";
import { date, dateTime } from "../common/format";
import { StatusActions } from "../common/StatusActions";
import { Breadcrumbs, Facts, Loaded, PageHeader, Section } from "../common/ui";
import { InspectionsSection } from "../inspections/InspectionsSection";
import { SurveyInventorySection } from "../inventory/SurveyInventorySection";
import { useOrg } from "../organizations/OrgContext";
import { useBuilding, useProject } from "../projects/queries";

import { useSetSurveyStatus, useSurvey, type SurveyStatus } from "./queries";

export function SurveyDetailPage() {
  const { orgId, membership } = useOrg();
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
              { label: "Projects", to: `/orgs/${orgId}/projects` },
              {
                label: project.data?.name ?? "Project",
                to: `/orgs/${orgId}/projects/${s.project_id}`,
              },
              {
                label: building.data?.name ?? "Building",
                to: `/orgs/${orgId}/buildings/${s.building_id}`,
              },
              { label: "Survey" },
            ]}
          />
          <PageHeader title="Pre-demolition survey" badges={<Badge>{label(s.status)}</Badge>} />
          <Facts
            rows={[
              ["Surveyor", s.surveyor_name],
              ["Started on", s.started_on ? date(s.started_on) : null],
              ["Completed on", s.completed_on ? date(s.completed_on) : null],
              ["Summary", s.summary],
              ["Updated", dateTime(s.updated_at)],
            ]}
          />
          {canWrite && nextStates(SURVEY, s.status).length > 0 ? (
            <Section title="Status">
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
            stateLabel={label(s.status)}
          />
          <SurveyInventorySection survey={s} />
        </>
      )}
    </Loaded>
  );
}
