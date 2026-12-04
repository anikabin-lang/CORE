import { useState } from "react";
import { Link, useParams } from "react-router";

import { Badge, StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SourceBadge } from "../../components/MockBadge";
import { EmptyState } from "../../components/States";
import { can } from "../../lib/permissions";
import { dateTime } from "../common/format";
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
  CONDITIONS,
  DIMENSION_BASES,
  isMockTaxonomy,
  labelOf,
  person,
  REUSE,
  words,
} from "./vocabulary";

function size(item: Item): string | null {
  const parts = [item.width_mm, item.height_mm, item.depth_mm];
  if (parts.every((p) => p === null)) return null;
  const shown = parts.map((p) => (p === null ? "—" : String(Number(p)))).join(" × ");
  const basis = item.dimension_basis ? ` (${labelOf(DIMENSION_BASES, item.dimension_basis)})` : "";
  return `${shown} mm${basis}`;
}

function ItemCrumbs({ item }: { item: Item }) {
  const { orgId } = useOrg();
  const survey = useSurvey(orgId, item.survey_id);
  const project = useProject(orgId, survey.data?.project_id ?? "");
  const building = useBuilding(orgId, survey.data?.building_id ?? "");
  const s = survey.data;
  return (
    <Breadcrumbs
      items={[
        { label: "Inventory", to: `/orgs/${orgId}/inventory` },
        ...(s
          ? [
              {
                label: project.data?.name ?? "Project",
                to: `/orgs/${orgId}/projects/${s.project_id}`,
              },
              {
                label: building.data?.name ?? "Building",
                to: `/orgs/${orgId}/buildings/${s.building_id}`,
              },
            ]
          : []),
        { label: "Survey", to: `/orgs/${orgId}/surveys/${item.survey_id}#inventory` },
        { label: words(item.category) },
      ]}
    />
  );
}

function ItemDetail({ item }: { item: Item }) {
  const { orgId, membership, me } = useOrg();
  const survey = useSurvey(orgId, item.survey_id);
  const [adding, setAdding] = useState(false);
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
        eyebrow="Inventory item"
        title={words(item.category)}
        badges={
          <>
            <StatusBadge status={item.status} />
            <SourceBadge source={prediction.data?.source} />
            {mockTaxonomy ? <Badge tone="mock">MOCK TAXONOMY</Badge> : null}
          </>
        }
        description={
          item.category_basis === "ai_reviewed"
            ? "Recorded from a reviewed detection. A person accepted or corrected it before the item was created."
            : "Recorded manually by a person, without a detection."
        }
      />
      {survey.data && frozen ? <FrozenNotice /> : null}
      {writable ? (
        <Section title="Decision">
          <ItemActions item={item} />
        </Section>
      ) : null}
      <Section title="Component">
        <Facts
          rows={[
            ["Category", words(item.category)],
            ["Subcategory", item.subcategory ? words(item.subcategory) : null],
            ["Primary material", item.primary_material ? words(item.primary_material) : null],
            ["Quantity", amount(item.quantity, item.unit)],
            ["Condition", labelOf(CONDITIONS, item.condition)],
            ["Reuse potential", labelOf(REUSE, item.reuse_potential)],
            ["Size (W × H × D)", size(item)],
            ["Level", item.level],
            ["Zone or room", item.zone_or_room],
            ["Location note", item.location_note],
            ["Description", item.description],
          ]}
        />
      </Section>
      <Section
        title="Provenance"
        note={
          mockTaxonomy
            ? "The category vocabulary is a provisional mock taxonomy, pending the AI workstream's published taxonomy."
            : undefined
        }
      >
        <Facts
          rows={[
            [
              "Category basis",
              item.category_basis === "ai_reviewed" ? "Reviewed detection" : "Manual",
            ],
            ["Taxonomy", `${item.taxonomy_id} / ${item.taxonomy_version}`],
            [
              "Created",
              `${dateTime(item.created_at)} · ${person(item.created_by, me.user.id) ?? ""}`,
            ],
            [
              "Confirmed",
              item.confirmed_at
                ? `${dateTime(item.confirmed_at)} · ${person(item.confirmed_by, me.user.id) ?? ""}`
                : null,
            ],
            ["Withdrawn", item.withdrawn_at ? dateTime(item.withdrawn_at) : null],
            ["Withdraw reason", item.withdraw_reason],
            ["Last changed", dateTime(item.updated_at)],
          ]}
        />
      </Section>
      <Section
        title="Evidence"
        note="Photographs that support this item. Evidence is never removed; withdraw the item instead."
        actions={
          writable && !adding ? (
            <Button variant="secondary" onClick={() => setAdding(true)}>
              Add evidence
            </Button>
          ) : null
        }
      >
        {adding && writable ? (
          <AddEvidenceForm item={item} onDone={() => setAdding(false)} />
        ) : null}
        {evidence.length === 0 ? (
          <EmptyState title="No evidence">
            This item has no photographs yet.
            {item.category_basis === "manual" ? " Manual items do not need one." : ""}
          </EmptyState>
        ) : (
          <EvidenceList evidence={evidence} />
        )}
      </Section>
      <p>
        <Link to={`/orgs/${orgId}/surveys/${item.survey_id}#inventory`}>
          Back to the survey&apos;s inventory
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
