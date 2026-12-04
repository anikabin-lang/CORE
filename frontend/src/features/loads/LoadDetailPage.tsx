import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { Link, useParams } from "react-router";
import { z } from "zod";

import type { LoadDetail, Weighbridge } from "../../api/types";
import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { DataTable } from "../../components/DataTable";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { label, LOAD, LOAD_ACCEPTS_INSPECTIONS, nextStates } from "../../lib/lifecycle";
import { can } from "../../lib/permissions";
import { dash, dateTime } from "../common/format";
import { StatusActions } from "../common/StatusActions";
import {
  applyServerError,
  Breadcrumbs,
  Facts,
  FormCard,
  FormError,
  Loaded,
  PageHeader,
  Section,
} from "../common/ui";
import { InspectionsSection } from "../inspections/InspectionsSection";
import { MediaSection } from "../media/MediaSection";
import { useOrg } from "../organizations/OrgContext";
import { useProject } from "../projects/queries";
import { useSite } from "../sites/queries";

import { useLoad, useRecordWeighbridge, useSetLoadStatus, type LoadStatus } from "./queries";
import {
  checkWeighbridge,
  toWeighbridgeBody,
  WB_NAMES,
  wbDefaults,
  wbFields,
  WeighbridgeFields,
} from "./weighbridge";

const schema = wbFields
  .extend({ correction_reason: z.string().max(1000, "At most 1000 characters") })
  .superRefine((v, ctx) => checkWeighbridge(v, ctx));
type Values = z.infer<typeof schema>;

function WeighbridgeForm({
  loadId,
  correcting,
  onDone,
}: {
  loadId: string;
  correcting: Weighbridge | null;
  onDone: () => void;
}) {
  const { orgId } = useOrg();
  const toast = useToast();
  const record = useRecordWeighbridge(orgId, loadId);
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, control, formState } = useForm<Values>({
    resolver: zodResolver(
      correcting
        ? schema.refine((v) => v.correction_reason.trim() !== "", {
            path: ["correction_reason"],
            message: "Say why the record is corrected",
          })
        : schema,
    ),
    defaultValues: { ...wbDefaults, correction_reason: "" },
  });
  const mode = useWatch({ control, name: "mode" });
  const err = formState.errors;
  const submit = handleSubmit(async (v) => {
    setFormError(null);
    try {
      await record.mutateAsync({
        ...toWeighbridgeBody(v),
        ...(correcting
          ? { supersedes_id: correcting.id, correction_reason: v.correction_reason.trim() }
          : {}),
      });
      toast.push("info", correcting ? "Correction recorded." : "Weighbridge record added.");
      onDone();
    } catch (e) {
      setFormError(applyServerError(e, setError, [...WB_NAMES, "correction_reason"]));
    }
  });
  return (
    <FormCard
      title={correcting ? "Correct weighbridge record" : "New weighbridge record"}
      onSubmit={(e) => void submit(e)}
      submit={correcting ? "Record correction" : "Add record"}
      busy={record.isPending}
      onCancel={onDone}
    >
      {correcting ? (
        <p>
          This adds a new record that supersedes the one with net {correcting.net_kg} kg. The
          original is kept as history.
        </p>
      ) : null}
      <WeighbridgeFields register={register} errors={err} mode={mode} />
      {correcting ? (
        <TextField
          label="Reason for the correction"
          error={err.correction_reason?.message}
          {...register("correction_reason")}
        />
      ) : null}
      <FormError message={formError} />
    </FormCard>
  );
}

const when = (r: Weighbridge) => dateTime(r.measured_at);

function WeighbridgeSection({ load, canWrite }: { load: LoadDetail; canWrite: boolean }) {
  const [form, setForm] = useState<{ correcting: Weighbridge | null } | null>(null);
  const current = load.weighbridge_records.filter((r) => r.is_current);
  const history = load.weighbridge_records.filter((r) => !r.is_current);
  return (
    <Section
      title="Measured weights (weighbridge)"
      note="Measured at the weighbridge. Records are never edited; a correction adds a new record."
    >
      {canWrite && !form ? (
        <Button onClick={() => setForm({ correcting: null })}>Add weighbridge record</Button>
      ) : null}
      {form ? (
        <WeighbridgeForm
          loadId={load.id}
          correcting={form.correcting}
          onDone={() => setForm(null)}
        />
      ) : null}
      {current.length === 0 ? (
        <p>No weighbridge record yet.</p>
      ) : (
        <DataTable
          caption="Current weighbridge records"
          rows={current}
          rowKey={(r) => r.id}
          columns={[
            { header: "Net (kg)", cell: (r) => <strong>{r.net_kg}</strong> },
            { header: "Gross (kg)", cell: (r) => dash(r.gross_kg) },
            { header: "Tare (kg)", cell: (r) => dash(r.tare_kg) },
            { header: "Ticket", cell: (r) => dash(r.ticket_reference) },
            { header: "Measured", cell: when },
            { header: "Entered in", cell: (r) => r.entered_unit },
            {
              header: "Action",
              cell: (r) =>
                canWrite ? (
                  <Button variant="secondary" onClick={() => setForm({ correcting: r })}>
                    Correct
                  </Button>
                ) : (
                  "—"
                ),
            },
          ]}
        />
      )}
      {history.length > 0 ? (
        <>
          <h3>Superseded records</h3>
          <DataTable
            caption="Superseded weighbridge records"
            rows={history}
            rowKey={(r) => r.id}
            columns={[
              { header: "Net (kg)", cell: (r) => r.net_kg },
              { header: "Measured", cell: when },
              { header: "Ticket", cell: (r) => dash(r.ticket_reference) },
              {
                header: "Superseded because",
                cell: (r) =>
                  dash(
                    load.weighbridge_records.find((n) => n.supersedes_id === r.id)
                      ?.correction_reason,
                  ),
              },
            ]}
          />
        </>
      ) : null}
    </Section>
  );
}

function Origin({ load }: { load: LoadDetail }) {
  const { orgId } = useOrg();
  const o = load.origin;
  const project = useProject(orgId, o.project_id ?? "");
  return (
    <Section
      title="Declared origin"
      note="As declared by the sender or the paperwork, not measured or verified."
    >
      <Facts
        rows={[
          ["Origin", label(o.kind)],
          [
            "Project",
            o.project_id ? (
              <Link key="p" to={`/orgs/${orgId}/projects/${o.project_id}`}>
                {project.data?.name ?? "Project"}
              </Link>
            ) : null,
          ],
          ["Declared material", o.declared_material],
          ["Declared source activity", label(o.declared_source_activity)],
          ["Declared by", o.declared_by],
          ["Organisation", o.org_name],
          ["Contact", o.contact],
          ["Site address", o.site_address],
          ["Haulier", o.haulier],
          ["Vehicle registration", o.vehicle_registration],
          ["Transport document no.", o.transport_document_no],
          ["Generator registration no.", o.generator_registration_no],
          ["External reference", o.external_ref],
          ["Recorded", o.recorded_at ? dateTime(o.recorded_at) : null],
        ]}
      />
    </Section>
  );
}

export function LoadDetailPage() {
  const { orgId, membership } = useOrg();
  const { loadId = "" } = useParams();
  const load = useLoad(orgId, loadId);
  const site = useSite(orgId, load.data?.site_id ?? "");
  const setStatus = useSetLoadStatus(orgId, loadId);
  const canWrite = can(membership.role, "load.write");
  const canInspect = can(membership.role, "inspection.write");

  return (
    <Loaded query={load}>
      {(l) => (
        <>
          <Breadcrumbs
            items={[
              { label: "Incoming loads", to: `/orgs/${orgId}/loads` },
              { label: l.reference },
            ]}
          />
          <PageHeader
            title={`Load ${l.reference}`}
            eyebrow="Incoming load"
            badges={<StatusBadge status={l.status} />}
          />
          <Facts
            rows={[
              [
                "Receiving site",
                <Link key="s" to={`/orgs/${orgId}/sites/${l.site_id}`}>
                  {site.data?.name ?? "Site"}
                </Link>,
              ],
              ["Received", dateTime(l.received_at)],
              ["Notes", l.notes],
              ["Updated", dateTime(l.updated_at)],
            ]}
          />
          {canWrite && nextStates(LOAD, l.status).length > 0 ? (
            <Section title="Status">
              <StatusActions
                states={nextStates(LOAD, l.status)}
                onMove={(s) => setStatus.mutate(s as LoadStatus)}
                busy={setStatus.isPending}
                error={setStatus.error}
              />
            </Section>
          ) : null}
          <Origin load={l} />
          <WeighbridgeSection load={l} canWrite={canWrite} />
          <InspectionsSection
            parent={{ loadId: l.id }}
            accepts={LOAD_ACCEPTS_INSPECTIONS.includes(l.status)}
            stateLabel={label(l.status)}
          />
          <MediaSection
            title="Load documents"
            target={{ loadId: l.id }}
            canUpload={canInspect}
            closedReason={null}
          />
        </>
      )}
    </Loaded>
  );
}
