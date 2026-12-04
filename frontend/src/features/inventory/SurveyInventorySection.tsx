import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router";

import type { Survey } from "../../api/types";
import { Badge, StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SelectField } from "../../components/Fields";
import { can } from "../../lib/permissions";
import { dateTime } from "../common/format";
import { PagedTable, Section } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { CreateItemForm } from "./CreateItemForm";
import styles from "./inventory.module.css";
import { useSurveyInventory, type Item, type ItemStatus } from "./queries";
import { amount, isMockTaxonomy, labelOf, REUSE, words } from "./vocabulary";

/** True when the survey's inventory can no longer change (D-028: a completed survey freezes it). */
export const isFrozen = (survey: Pick<Survey, "status">): boolean => survey.status === "completed";

export function FrozenNotice() {
  return (
    <p className={styles.notice} role="note">
      <strong>Frozen</strong>
      This survey is completed, so its inventory is frozen: no new items, edits, evidence,
      confirmations or withdrawals.
    </p>
  );
}

function ItemsTable({ surveyId, status }: { surveyId: string; status: ItemStatus | undefined }) {
  const { orgId } = useOrg();
  const items = useSurveyInventory(orgId, surveyId, status);
  return (
    <PagedTable<Item>
      query={items}
      caption="Inventory items"
      rowKey={(i) => i.id}
      empty={{
        title: status ? `No ${status} items` : "No inventory items yet",
        text: "Items are recorded from reviewed detections or entered manually.",
      }}
      columns={[
        {
          header: "Component",
          cell: (i) => (
            <span className={styles.choiceText}>
              <Link to={`/orgs/${orgId}/inventory-items/${i.id}`}>{words(i.category)}</Link>
              {i.subcategory ? <span className={styles.meta}>{words(i.subcategory)}</span> : null}
            </span>
          ),
        },
        { header: "Quantity", cell: (i) => amount(i.quantity, i.unit) },
        {
          header: "Basis",
          cell: (i) => (
            <span className={styles.choiceBadges}>
              {i.category_basis === "ai_reviewed" ? "Reviewed detection" : "Manual"}
              {isMockTaxonomy(i.taxonomy_id) ? <Badge tone="mock">MOCK TAXONOMY</Badge> : null}
            </span>
          ),
        },
        { header: "Reuse", cell: (i) => labelOf(REUSE, i.reuse_potential) },
        { header: "Status", cell: (i) => <StatusBadge status={i.status} /> },
        { header: "Evidence", cell: (i) => String(i.evidence_count) },
        { header: "Created", cell: (i) => dateTime(i.created_at) },
      ]}
    />
  );
}

/** A survey's component inventory: its items, and a form to record one while it is open. */
export function SurveyInventorySection({ survey }: { survey: Survey }) {
  const { membership } = useOrg();
  const [creating, setCreating] = useState(false);
  const [status, setStatus] = useState<ItemStatus | "">("");
  const frozen = isFrozen(survey);
  const canWrite = can(membership.role, "inventory.write");
  const { hash } = useLocation();
  const anchor = useRef<HTMLDivElement>(null);
  // Links to "#inventory" (from the hub and item pages) land on this section.
  useEffect(() => {
    if (hash === "#inventory") anchor.current?.scrollIntoView?.({ block: "start" });
  }, [hash]);
  return (
    <div id="inventory" ref={anchor}>
      <Section
        title="Component inventory"
        note="Reusable and recoverable components recorded in this survey. Draft items must be confirmed or withdrawn before the survey can be completed."
        actions={
          canWrite && !frozen && !creating ? (
            <Button onClick={() => setCreating(true)}>New inventory item</Button>
          ) : null
        }
      >
        {frozen ? <FrozenNotice /> : null}
        {creating && !frozen ? (
          <CreateItemForm surveyId={survey.id} onDone={() => setCreating(false)} />
        ) : null}
        <div className={styles.filter}>
          <SelectField
            label="Show"
            value={status}
            onChange={(e) => setStatus(e.target.value as ItemStatus | "")}
          >
            <option value="">All items</option>
            <option value="draft">Draft</option>
            <option value="confirmed">Confirmed</option>
            <option value="withdrawn">Withdrawn</option>
          </SelectField>
        </div>
        <ItemsTable surveyId={survey.id} status={status || undefined} />
      </Section>
    </div>
  );
}
