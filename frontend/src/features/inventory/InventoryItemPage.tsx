import { useState } from "react";
import { Link, useParams } from "react-router";

import { Badge, StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SourceBadge } from "../../components/MockBadge";
import { EmptyState } from "../../components/States";
import { useI18n } from "../../i18n/I18nProvider";
import { can } from "../../lib/permissions";
import { Breadcrumbs, Facts, Loaded, PageHeader, Section } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";
import { useBuilding, useProject } from "../projects/queries";
import { useSurvey } from "../surveys/queries";

import { AddEvidenceForm } from "./AddEvidenceForm";
import { EvidenceList } from "./EvidenceList";
import { ItemActions } from "./ItemActions";
import { useInventoryItem, usePrediction, type Item } from "./queries";
import { FrozenNotice, isFrozen } from "./SurveyInventorySection";
import {
  amount,
  categoryLabel,
  conditionLabel,
  dimensionBasisLabel,
  isMockTaxonomy,
  person,
  reuseLabel,
  words,
} from "./vocabulary";

function ItemCrumbs({ item }: { item: Item }) {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const survey = useSurvey(orgId, item.survey_id);
  const project = useProject(orgId, survey.data?.project_id ?? "");
  const building = useBuilding(orgId, survey.data?.building_id ?? "");
  const s = survey.data;
  return (
    <Breadcrumbs
      items={[
        { label: t("inventory.title"), to: `/orgs/${orgId}/inventory` },
        ...(s
          ? [
              {
                label: project.data?.name ?? t("projects.projectCol"),
                to: `/orgs/${orgId}/projects/${s.project_id}`,
              },
              {
                label: building.data?.name ?? t("projects.buildingCol"),
                to: `/orgs/${orgId}/buildings/${s.building_id}`,
              },
            ]
          : []),
        {
          label: t("projects.surveyCol"),
          to: `/orgs/${orgId}/surveys/${item.survey_id}#inventory`,
        },
        { label: categoryLabel(item.category, t) },
      ]}
    />
  );
}

/** "300 × 200 × – mm (measured)", or null when nothing was measured. */
function sizeText(item: Item, t: ReturnType<typeof useI18n>["t"]): string | null {
  const parts = [item.width_mm, item.height_mm, item.depth_mm];
  if (parts.every((p) => p === null)) return null;
  const shown = parts
    .map((p) => (p === null ? t("common.noneDash") : String(Number(p))))
    .join(" × ");
  const basis = item.dimension_basis ? ` (${dimensionBasisLabel(item.dimension_basis, t)})` : "";
  return `${shown} mm${basis}`;
}

function ComponentFacts({ item }: { item: Item }) {
  const { t } = useI18n();
  return (
    <Section title={t("inventory.componentTitle")}>
      <Facts
        rows={[
          [t("inventory.categoryLabel"), categoryLabel(item.category, t)],
          [t("inventory.subcategoryLabel"), item.subcategory ? words(item.subcategory) : null],
          [
            t("inventory.primaryMaterialLabel"),
            item.primary_material ? words(item.primary_material) : null,
          ],
          [t("inventory.quantityLabel"), amount(item.quantity, item.unit)],
          [t("inventory.conditionLabel"), conditionLabel(item.condition, t)],
          [t("inventory.reuseLabel"), reuseLabel(item.reuse_potential, t)],
          [t("inventory.sizeLabel"), sizeText(item, t)],
          [t("inventory.levelLabel"), item.level],
          [t("inventory.zoneLabel"), item.zone_or_room],
          [t("inventory.locationNoteLabel"), item.location_note],
          [t("inventory.descriptionLabel"), item.description],
        ]}
      />
    </Section>
  );
}

function ProvenanceFacts({ item, mockTaxonomy }: { item: Item; mockTaxonomy: boolean }) {
  const { me } = useOrg();
  const { t, formatDateTime } = useI18n();
  const byPerson = (at: string, who: string | null | undefined) =>
    `${formatDateTime(at)} · ${person(who ?? null, me.user.id, t) ?? ""}`;
  return (
    <Section
      title={t("inventory.provenanceTitle")}
      note={mockTaxonomy ? t("inventory.provenanceMockNote") : undefined}
    >
      <Facts
        rows={[
          [
            t("inventory.categoryBasisLabel"),
            item.category_basis === "ai_reviewed"
              ? t("inventory.basisReviewed")
              : t("inventory.basisManual"),
          ],
          [t("inventory.taxonomyLabel"), `${item.taxonomy_id} / ${item.taxonomy_version}`],
          [t("inventory.createdLabel"), byPerson(item.created_at, item.created_by)],
          [
            t("inventory.confirmedLabel"),
            item.confirmed_at ? byPerson(item.confirmed_at, item.confirmed_by) : null,
          ],
          [
            t("inventory.withdrawnLabel"),
            item.withdrawn_at ? formatDateTime(item.withdrawn_at) : null,
          ],
          [t("inventory.withdrawReasonLabel"), item.withdraw_reason],
          [t("inventory.lastChangedLabel"), formatDateTime(item.updated_at)],
        ]}
      />
    </Section>
  );
}

function EvidenceSection({ item, writable }: { item: Item; writable: boolean }) {
  const { t } = useI18n();
  const [adding, setAdding] = useState(false);
  const evidence = item.evidence ?? [];
  return (
    <Section
      title={t("inventory.evidenceTitle")}
      note={t("inventory.evidenceNote")}
      actions={
        writable && !adding ? (
          <Button variant="secondary" onClick={() => setAdding(true)}>
            {t("inventory.addEvidenceSubmit")}
          </Button>
        ) : null
      }
    >
      {adding && writable ? <AddEvidenceForm item={item} onDone={() => setAdding(false)} /> : null}
      {evidence.length === 0 ? (
        <EmptyState title={t("inventory.noEvidenceTitle")}>
          {t("inventory.noEvidenceText")}
          {item.category_basis === "manual" ? t("inventory.noEvidenceManualExtra") : ""}
        </EmptyState>
      ) : (
        <EvidenceList evidence={evidence} />
      )}
    </Section>
  );
}

function ItemDetail({ item }: { item: Item }) {
  const { orgId, membership } = useOrg();
  const { t } = useI18n();
  const survey = useSurvey(orgId, item.survey_id);
  const canWrite = can(membership.role, "inventory.write");
  // Until the survey is known, assume frozen: never offer a change the server may refuse.
  const frozen = survey.data ? isFrozen(survey.data) : true;
  const mockTaxonomy = isMockTaxonomy(item.taxonomy_id);
  const evidence = item.evidence ?? [];
  // An AI-derived item's category comes from its detection: label it when that was mock output.
  const detection =
    evidence.find((e) => e.role === "primary" && e.prediction_id) ??
    evidence.find((e) => e.prediction_id);
  const prediction = usePrediction(orgId, detection?.prediction_id ?? null);
  const writable = canWrite && !frozen && item.status !== "withdrawn";

  return (
    <>
      <ItemCrumbs item={item} />
      <PageHeader
        eyebrow={t("inventory.itemTitle")}
        title={categoryLabel(item.category, t)}
        badges={
          <>
            <StatusBadge status={item.status} />
            <SourceBadge source={prediction.data?.source} />
            {mockTaxonomy ? <Badge tone="mock">MOCK TAXONOMY</Badge> : null}
          </>
        }
        description={
          item.category_basis === "ai_reviewed"
            ? t("inventory.recordedFromDetection")
            : t("inventory.recordedManual")
        }
      />
      {survey.data && frozen ? <FrozenNotice /> : null}
      {writable ? (
        <Section title={t("inventory.decisionTitle")}>
          <ItemActions item={item} />
        </Section>
      ) : null}
      <ComponentFacts item={item} />
      <ProvenanceFacts item={item} mockTaxonomy={mockTaxonomy} />
      <EvidenceSection item={item} writable={writable} />
      <p>
        <Link to={`/orgs/${orgId}/surveys/${item.survey_id}#inventory`}>
          {t("inventory.backToSurvey")}
        </Link>
      </p>
    </>
  );
}

/** ``/orgs/:orgId/inventory-items/:itemId``: one component, its evidence and its decisions. */
export function InventoryItemPage() {
  const { orgId } = useOrg();
  const { itemId = "" } = useParams();
  const item = useInventoryItem(orgId, itemId);
  return <Loaded query={item}>{(i) => <ItemDetail item={i} />}</Loaded>;
}
