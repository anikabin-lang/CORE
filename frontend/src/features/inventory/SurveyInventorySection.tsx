import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router";

import type { Survey } from "../../api/types";
import { Badge, StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SelectField } from "../../components/Fields";
import { useI18n } from "../../i18n/I18nProvider";
import { can } from "../../lib/permissions";
import { PagedTable, Section } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { CreateItemForm } from "./CreateItemForm";
import styles from "./inventory.module.css";
import { useSurveyInventory, type Item, type ItemStatus } from "./queries";
import { amount, categoryLabel, isMockTaxonomy, reuseLabel, words } from "./vocabulary";

/** True when the survey's inventory can no longer change (D-028: a completed survey freezes it). */
export const isFrozen = (survey: Pick<Survey, "status">): boolean => survey.status === "completed";

export function FrozenNotice() {
  const { t } = useI18n();
  return (
    <p className={styles.notice} role="note">
      <strong>{t("inventory.frozenTitle")}</strong>
      {t("inventory.frozenBody")}
    </p>
  );
}

function ItemsTable({ surveyId, status }: { surveyId: string; status: ItemStatus | undefined }) {
  const { orgId } = useOrg();
  const { t, formatDateTime } = useI18n();
  const items = useSurveyInventory(orgId, surveyId, status);
  const statusDisplay = status
    ? status === "draft"
      ? t("inventory.statusDraft")
      : status === "confirmed"
        ? t("inventory.statusConfirmed")
        : t("inventory.statusWithdrawn")
    : "";
  return (
    <PagedTable<Item>
      query={items}
      caption={t("inventory.itemsCaption")}
      rowKey={(i) => i.id}
      empty={{
        title: status
          ? t("inventory.noStatusItems", { status: statusDisplay.toLowerCase() })
          : t("inventory.noItemsYet"),
        text: t("inventory.emptyRecordedText"),
      }}
      columns={[
        {
          header: t("inventory.colComponent"),
          cell: (i) => (
            <span className={styles.choiceText}>
              <Link to={`/orgs/${orgId}/inventory-items/${i.id}`}>
                {categoryLabel(i.category, t)}
              </Link>
              {i.subcategory ? <span className={styles.meta}>{words(i.subcategory)}</span> : null}
            </span>
          ),
        },
        { header: t("inventory.quantityLabel"), cell: (i) => amount(i.quantity, i.unit) },
        {
          header: t("inventory.colBasis"),
          cell: (i) => (
            <span className={styles.choiceBadges}>
              {i.category_basis === "ai_reviewed"
                ? t("inventory.basisReviewed")
                : t("inventory.basisManual")}
              {isMockTaxonomy(i.taxonomy_id) ? <Badge tone="mock">MOCK TAXONOMY</Badge> : null}
            </span>
          ),
        },
        { header: t("inventory.colReuse"), cell: (i) => reuseLabel(i.reuse_potential, t) },
        { header: t("inventory.colStatus"), cell: (i) => <StatusBadge status={i.status} /> },
        { header: t("inventory.colEvidence"), cell: (i) => String(i.evidence_count) },
        { header: t("inventory.colCreated"), cell: (i) => formatDateTime(i.created_at) },
      ]}
    />
  );
}

/** A survey's component inventory: its items, and a form to record one while it is open. */
export function SurveyInventorySection({ survey }: { survey: Survey }) {
  const { membership } = useOrg();
  const { t } = useI18n();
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
        title={t("inventory.sectionTitle")}
        note={t("inventory.sectionNote")}
        actions={
          canWrite && !frozen && !creating ? (
            <Button onClick={() => setCreating(true)}>{t("inventory.newButton")}</Button>
          ) : null
        }
      >
        {frozen ? <FrozenNotice /> : null}
        {creating && !frozen ? (
          <CreateItemForm surveyId={survey.id} onDone={() => setCreating(false)} />
        ) : null}
        <div className={styles.filter}>
          <SelectField
            label={t("inventory.showLabel")}
            value={status}
            onChange={(e) => setStatus(e.target.value as ItemStatus | "")}
          >
            <option value="">{t("inventory.allItems")}</option>
            <option value="draft">{t("inventory.statusDraft")}</option>
            <option value="confirmed">{t("inventory.statusConfirmed")}</option>
            <option value="withdrawn">{t("inventory.statusWithdrawn")}</option>
          </SelectField>
        </div>
        <ItemsTable surveyId={survey.id} status={status || undefined} />
      </Section>
    </div>
  );
}
