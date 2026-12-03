import { useSearchParams } from "react-router";

import { SelectField } from "../../components/Fields";
import { Breadcrumbs, PageHeader } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { InspectionsTable } from "./InspectionsSection";
import { useInspections, type InspectionStatus } from "./queries";

const STATUSES: InspectionStatus[] = ["open", "completed", "void"];

export function InspectionsPage() {
  const { orgId } = useOrg();
  const [params, setParams] = useSearchParams();
  const status = STATUSES.find((s) => s === params.get("status"));
  const inspections = useInspections(orgId, status ? { status } : {});
  return (
    <>
      <Breadcrumbs items={[{ label: "Inspections" }]} />
      <PageHeader title="Inspections" />
      <p>
        Inspections are created from a survey (pre-demolition) or an incoming load
        (post-demolition).
      </p>
      <SelectField
        label="Status"
        value={status ?? ""}
        onChange={(e) => setParams(e.target.value ? { status: e.target.value } : {})}
      >
        <option value="">All statuses</option>
        {STATUSES.map((s) => (
          <option key={s} value={s}>
            {s}
          </option>
        ))}
      </SelectField>
      <InspectionsTable query={inspections} />
    </>
  );
}
