import { useState } from "react";
import { Link, useParams } from "react-router";

import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { TextField } from "../../components/TextField";
import { can } from "../../lib/permissions";
import { dateTime } from "../common/format";
import {
  ActionError,
  Breadcrumbs,
  Facts,
  Loaded,
  PageHeader,
  Section,
  type Crumb,
} from "../common/ui";
import styles from "../common/common.module.css";
import { useLoad } from "../loads/queries";
import { MediaSection } from "../media/MediaSection";
import { useOrg } from "../organizations/OrgContext";
import { useBuilding, useProject } from "../projects/queries";
import { ReviewWorkspace } from "../review/ReviewWorkspace";
import { useSurvey } from "../surveys/queries";

import { useInspection, useSetInspectionStatus } from "./queries";

/** Breadcrumbs back to the survey or the load the inspection belongs to. */
function useSourceCrumbs(surveyId: string | null, loadId: string | null): Crumb[] {
  const { orgId } = useOrg();
  const survey = useSurvey(orgId, surveyId ?? "");
  const project = useProject(orgId, survey.data?.project_id ?? "");
  const building = useBuilding(orgId, survey.data?.building_id ?? "");
  const load = useLoad(orgId, loadId ?? "");
  const base = `/orgs/${orgId}`;
  if (surveyId) {
    return [
      { label: "Projects", to: `${base}/projects` },
      {
        label: project.data?.name ?? "Project",
        ...(survey.data ? { to: `${base}/projects/${survey.data.project_id}` } : {}),
      },
      {
        label: building.data?.name ?? "Building",
        ...(survey.data ? { to: `${base}/buildings/${survey.data.building_id}` } : {}),
      },
      { label: "Survey", to: `${base}/surveys/${surveyId}` },
    ];
  }
  return [
    { label: "Incoming loads", to: `${base}/loads` },
    { label: load.data?.reference ?? "Load", to: `${base}/loads/${loadId ?? ""}` },
  ];
}

function Lifecycle({ inspectionId }: { inspectionId: string }) {
  const { orgId } = useOrg();
  const set = useSetInspectionStatus(orgId, inspectionId);
  const [voiding, setVoiding] = useState(false);
  const [reason, setReason] = useState("");
  return (
    <Section
      title="Status"
      note="A completed or void inspection is final and accepts no new media."
    >
      <div className={styles.row}>
        <Button busy={set.isPending} onClick={() => set.mutate({ status: "completed" })}>
          Complete inspection
        </Button>
        {!voiding ? (
          <Button variant="danger" onClick={() => setVoiding(true)}>
            Void inspection
          </Button>
        ) : null}
      </div>
      {voiding ? (
        <form
          className={styles.card}
          aria-label="Void inspection"
          onSubmit={(e) => {
            e.preventDefault();
            set.mutate({
              status: "void",
              void_reason: reason.trim() === "" ? null : reason.trim(),
            });
          }}
        >
          <TextField
            label="Reason (optional)"
            value={reason}
            maxLength={1000}
            onChange={(e) => setReason(e.target.value)}
          />
          <div className={styles.row}>
            <Button type="submit" variant="danger" busy={set.isPending}>
              Confirm void
            </Button>
            <Button variant="secondary" onClick={() => setVoiding(false)}>
              Keep open
            </Button>
          </div>
        </form>
      ) : null}
      <ActionError error={set.error} />
    </Section>
  );
}

export function InspectionDetailPage() {
  const { orgId, membership } = useOrg();
  const { inspectionId = "" } = useParams();
  const inspection = useInspection(orgId, inspectionId);
  const crumbs = useSourceCrumbs(
    inspection.data?.survey_id ?? null,
    inspection.data?.load_id ?? null,
  );
  const canWrite = can(membership.role, "inspection.write");
  const [openMediaId, setOpenMediaId] = useState<string | null>(null);

  return (
    <Loaded query={inspection}>
      {(i) => (
        <>
          <Breadcrumbs
            items={[
              ...(i.survey_id || i.load_id
                ? crumbs
                : [{ label: "Inspections", to: `/orgs/${orgId}/inspections` }]),
              { label: "Inspection" },
            ]}
          />
          <PageHeader title="Inspection" badges={<Badge>{i.status}</Badge>} />
          <Facts
            rows={[
              ["Workflow", i.context === "pre_demolition" ? "Pre-demolition" : "Incoming load"],
              [
                "Source",
                i.survey_id ? (
                  <Link key="s" to={`/orgs/${orgId}/surveys/${i.survey_id}`}>
                    Survey
                  </Link>
                ) : (
                  <Link key="l" to={`/orgs/${orgId}/loads/${i.load_id ?? ""}`}>
                    Incoming load
                  </Link>
                ),
              ],
              ["Level", i.level],
              ["Zone or room", i.zone_or_room],
              ["Location note", i.location_note],
              ["Created", dateTime(i.created_at)],
              ["Completed", i.completed_at ? dateTime(i.completed_at) : null],
              ["Voided", i.voided_at ? dateTime(i.voided_at) : null],
              ["Void reason", i.void_reason],
            ]}
          />
          {canWrite && i.status === "open" ? <Lifecycle inspectionId={i.id} /> : null}
          <MediaSection
            title="Photographs"
            target={{ inspectionId: i.id }}
            canUpload={canWrite}
            closedReason={
              i.status === "open" ? null : `A ${i.status} inspection accepts no new media.`
            }
            onOpen={(m) => setOpenMediaId(m.id)}
            selectedId={openMediaId}
          />
          <ReviewWorkspace inspection={i} openMediaId={openMediaId} onOpenMedia={setOpenMediaId} />
        </>
      )}
    </Loaded>
  );
}
