import { useState } from "react";
import { Link, useParams } from "react-router";

import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { TextField } from "../../components/TextField";
import { useI18n } from "../../i18n/I18nProvider";
import { can } from "../../lib/permissions";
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
  const { t } = useI18n();
  const survey = useSurvey(orgId, surveyId ?? "");
  const project = useProject(orgId, survey.data?.project_id ?? "");
  const building = useBuilding(orgId, survey.data?.building_id ?? "");
  const load = useLoad(orgId, loadId ?? "");
  const base = `/orgs/${orgId}`;
  if (surveyId) {
    return [
      { label: t("projects.title"), to: `${base}/projects` },
      {
        label: project.data?.name ?? t("projects.projectCol"),
        ...(survey.data ? { to: `${base}/projects/${survey.data.project_id}` } : {}),
      },
      {
        label: building.data?.name ?? t("projects.buildingCol"),
        ...(survey.data ? { to: `${base}/buildings/${survey.data.building_id}` } : {}),
      },
      { label: t("inspections.surveyLink"), to: `${base}/surveys/${surveyId}` },
    ];
  }
  return [
    { label: t("loads.title"), to: `${base}/loads` },
    {
      label: load.data?.reference ?? t("inspections.loadFallback"),
      to: `${base}/loads/${loadId ?? ""}`,
    },
  ];
}

function Lifecycle({ inspectionId }: { inspectionId: string }) {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const set = useSetInspectionStatus(orgId, inspectionId);
  const [voiding, setVoiding] = useState(false);
  const [reason, setReason] = useState("");
  return (
    <Section title={t("inspections.lifecycleTitle")} note={t("inspections.lifecycleNote")}>
      <div className={styles.row}>
        <Button busy={set.isPending} onClick={() => set.mutate({ status: "completed" })}>
          {t("inspections.completeButton")}
        </Button>
        {!voiding ? (
          <Button variant="danger" onClick={() => setVoiding(true)}>
            {t("inspections.voidButton")}
          </Button>
        ) : null}
      </div>
      {voiding ? (
        <form
          className={styles.card}
          aria-label={t("inspections.voidFormLabel")}
          onSubmit={(e) => {
            e.preventDefault();
            set.mutate({
              status: "void",
              void_reason: reason.trim() === "" ? null : reason.trim(),
            });
          }}
        >
          <TextField
            label={t("inspections.reasonOptionalLabel")}
            value={reason}
            maxLength={1000}
            onChange={(e) => setReason(e.target.value)}
          />
          <div className={styles.row}>
            <Button type="submit" variant="danger" busy={set.isPending}>
              {t("inspections.voidConfirmButton")}
            </Button>
            <Button variant="secondary" onClick={() => setVoiding(false)}>
              {t("common.keepOpen")}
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
  const { t, localizeStatus, formatDateTime } = useI18n();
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
                : [{ label: t("inspections.title"), to: `/orgs/${orgId}/inspections` }]),
              { label: t("inspections.singleTitle") },
            ]}
          />
          <PageHeader
            title={t("inspections.singleTitle")}
            badges={<StatusBadge status={i.status} />}
          />
          <Facts
            rows={[
              [
                t("inspections.workflowLabel"),
                i.context === "pre_demolition"
                  ? t("inspections.workflowBefore")
                  : t("inspections.workflowAfter"),
              ],
              [
                t("inspections.sourceLabel"),
                i.survey_id ? (
                  <Link key="s" to={`/orgs/${orgId}/surveys/${i.survey_id}`}>
                    {t("inspections.surveyLink")}
                  </Link>
                ) : (
                  <Link key="l" to={`/orgs/${orgId}/loads/${i.load_id ?? ""}`}>
                    {t("inspections.loadLink")}
                  </Link>
                ),
              ],
              [t("inspections.levelLabel"), i.level],
              [t("inspections.zoneLabel"), i.zone_or_room],
              [t("inspections.locationNoteLabel"), i.location_note],
              [t("inspections.createdLabel"), formatDateTime(i.created_at)],
              [
                t("inspections.completedLabel"),
                i.completed_at ? formatDateTime(i.completed_at) : null,
              ],
              [t("inspections.voidedLabel"), i.voided_at ? formatDateTime(i.voided_at) : null],
              [t("inspections.voidReasonLabel"), i.void_reason],
            ]}
          />
          {canWrite && i.status === "open" ? <Lifecycle inspectionId={i.id} /> : null}
          <MediaSection
            title={t("media.sectionTitle")}
            target={{ inspectionId: i.id }}
            canUpload={canWrite && i.context !== "pre_demolition"}
            closedReason={
              i.context === "pre_demolition"
                ? t("inspections.beforeDeferredNote")
                : i.status === "open"
                  ? null
                  : t("inspections.closedMediaReason", { status: localizeStatus(i.status) })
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
