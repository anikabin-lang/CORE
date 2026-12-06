import { Link, useSearchParams } from "react-router";

import buttonStyles from "../../components/Button.module.css";
import { SelectField } from "../../components/Fields";
import { useI18n } from "../../i18n/I18nProvider";
import { can } from "../../lib/permissions";
import { Breadcrumbs, PageHeader } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { InspectionsTable } from "./InspectionsSection";
import { useInspections, type InspectionStatus } from "./queries";

const STATUSES: InspectionStatus[] = ["open", "completed", "void"];

export function InspectionsPage() {
  const { orgId, membership } = useOrg();
  const { t, localizeStatus } = useI18n();
  const [params, setParams] = useSearchParams();
  const status = STATUSES.find((s) => s === params.get("status"));
  const inspections = useInspections(orgId, status ? { status } : {});
  const canStart = can(membership.role, "inspection.write");
  return (
    <>
      <Breadcrumbs items={[{ label: t("inspections.title") }]} />
      <PageHeader
        title={t("inspections.title")}
        actions={
          canStart ? (
            <Link to="../start" className={`${buttonStyles.button} ${buttonStyles.primary}`}>
              {t("inspections.startButton")}
            </Link>
          ) : null
        }
      />
      <p>{t("inspections.listGuidance")}</p>
      <SelectField
        label={t("inspections.statusFilterLabel")}
        value={status ?? ""}
        onChange={(e) => setParams(e.target.value ? { status: e.target.value } : {})}
      >
        <option value="">{t("inspections.allStatuses")}</option>
        {STATUSES.map((s) => (
          <option key={s} value={s}>
            {localizeStatus(s)}
          </option>
        ))}
      </SelectField>
      <InspectionsTable query={inspections} />
    </>
  );
}
