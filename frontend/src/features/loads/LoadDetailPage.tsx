import { zodResolver } from "@hookform/resolvers/zod";
import { useMemo, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { Link, useParams } from "react-router";
import { z } from "zod";

import type { LoadDetail, Weighbridge } from "../../api/types";
import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { DataTable } from "../../components/DataTable";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { useI18n } from "../../i18n/I18nProvider";
import { LOAD, LOAD_ACCEPTS_INSPECTIONS, nextStates } from "../../lib/lifecycle";
import { can } from "../../lib/permissions";
import { dash } from "../common/format";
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

function buildWbSchema(t: ReturnType<typeof useI18n>["t"], correcting: boolean) {
  const base = wbFields
    .extend({ correction_reason: z.string().max(1000, t("common.maxChars", { max: 1000 })) })
    .superRefine((v, ctx) => checkWeighbridge(v, ctx, t));
  return correcting
    ? base.refine((v) => v.correction_reason.trim() !== "", {
        path: ["correction_reason"],
        message: t("loads.wbReasonRequired"),
      })
    : base;
}
type Values = z.infer<ReturnType<typeof buildWbSchema>>;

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
  const { t } = useI18n();
  const toast = useToast();
  const record = useRecordWeighbridge(orgId, loadId);
  const schema = useMemo(() => buildWbSchema(t, Boolean(correcting)), [t, correcting]);
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, control, formState } = useForm<Values>({
    resolver: zodResolver(schema),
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
      toast.push("info", correcting ? t("loads.wbCorrectedToast") : t("loads.wbAddedToast"));
      onDone();
    } catch (e) {
      setFormError(applyServerError(e, setError, [...WB_NAMES, "correction_reason"]));
    }
  });
  return (
    <FormCard
      title={correcting ? t("loads.wbCorrectTitle") : t("loads.wbNewTitle")}
      onSubmit={(e) => void submit(e)}
      submit={correcting ? t("loads.wbSubmitCorrect") : t("loads.wbSubmitAdd")}
      busy={record.isPending}
      onCancel={onDone}
    >
      {correcting ? <p>{t("loads.wbSupersedesNote", { net: correcting.net_kg })}</p> : null}
      <WeighbridgeFields register={register} errors={err} mode={mode} />
      {correcting ? (
        <TextField
          label={t("loads.wbReasonLabel")}
          error={err.correction_reason?.message}
          {...register("correction_reason")}
        />
      ) : null}
      <FormError message={formError} />
    </FormCard>
  );
}

function WeighbridgeSection({ load, canWrite }: { load: LoadDetail; canWrite: boolean }) {
  const { t, formatDateTime } = useI18n();
  const when = (r: Weighbridge) => formatDateTime(r.measured_at);
  const [form, setForm] = useState<{ correcting: Weighbridge | null } | null>(null);
  const current = load.weighbridge_records.filter((r) => r.is_current);
  const history = load.weighbridge_records.filter((r) => !r.is_current);
  return (
    <Section title={t("loads.wbSectionTitle")} note={t("loads.wbSectionNote")}>
      {canWrite && !form ? (
        <Button onClick={() => setForm({ correcting: null })}>{t("loads.addWeighbridge")}</Button>
      ) : null}
      {form ? (
        <WeighbridgeForm
          loadId={load.id}
          correcting={form.correcting}
          onDone={() => setForm(null)}
        />
      ) : null}
      {current.length === 0 ? (
        <p>{t("loads.wbNoRecordYet")}</p>
      ) : (
        <DataTable
          caption={t("loads.wbCurrentCaption")}
          rows={current}
          rowKey={(r) => r.id}
          columns={[
            { header: t("loads.wbColNetKg"), cell: (r) => <strong>{r.net_kg}</strong> },
            { header: t("loads.wbColGrossKg"), cell: (r) => dash(r.gross_kg) },
            { header: t("loads.wbColTareKg"), cell: (r) => dash(r.tare_kg) },
            { header: t("loads.wbColTicket"), cell: (r) => dash(r.ticket_reference) },
            { header: t("loads.wbColMeasured"), cell: when },
            { header: t("loads.wbColEnteredIn"), cell: (r) => r.entered_unit },
            {
              header: t("common.actionCol"),
              cell: (r) =>
                canWrite ? (
                  <Button variant="secondary" onClick={() => setForm({ correcting: r })}>
                    {t("loads.wbCorrectBtn")}
                  </Button>
                ) : (
                  t("common.noneDash")
                ),
            },
          ]}
        />
      )}
      {history.length > 0 ? (
        <>
          <h3>{t("loads.wbSupersededHeading")}</h3>
          <DataTable
            caption={t("loads.wbSupersededCaption")}
            rows={history}
            rowKey={(r) => r.id}
            columns={[
              { header: t("loads.wbColNetKg"), cell: (r) => r.net_kg },
              { header: t("loads.wbColMeasured"), cell: when },
              { header: t("loads.wbColTicket"), cell: (r) => dash(r.ticket_reference) },
              {
                header: t("loads.wbColSupersededWhy"),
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
  const { t, localizeOrigin, localizeActivity, formatDateTime } = useI18n();
  const o = load.origin;
  const project = useProject(orgId, o.project_id ?? "");
  return (
    <Section title={t("loads.originSection")} note={t("loads.originDetailNote")}>
      <Facts
        rows={[
          [t("loads.originKindLabel"), localizeOrigin(o.kind)],
          [
            t("loads.projectLabel"),
            o.project_id ? (
              <Link key="p" to={`/orgs/${orgId}/projects/${o.project_id}`}>
                {project.data?.name ?? t("loads.projectLabel")}
              </Link>
            ) : null,
          ],
          [t("loads.declaredMaterialLabel"), o.declared_material],
          [t("loads.sourceActivityLabel"), localizeActivity(o.declared_source_activity)],
          [t("loads.declaredByLabel"), o.declared_by],
          [t("loads.orgShort"), o.org_name],
          [t("loads.contactLabel"), o.contact],
          [t("loads.siteAddressShort"), o.site_address],
          [t("loads.haulierLabel"), o.haulier],
          [t("loads.vehicleRegLabel"), o.vehicle_registration],
          [t("loads.transportDocLabel"), o.transport_document_no],
          [t("loads.generatorRegLabel"), o.generator_registration_no],
          [t("loads.externalRefLabel"), o.external_ref],
          [t("loads.recordedLabel"), o.recorded_at ? formatDateTime(o.recorded_at) : null],
        ]}
      />
    </Section>
  );
}

export function LoadDetailPage() {
  const { orgId, membership } = useOrg();
  const { t, localizeStatus, formatDateTime } = useI18n();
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
              { label: t("loads.title"), to: `/orgs/${orgId}/loads` },
              { label: l.reference },
            ]}
          />
          <PageHeader
            title={t("loads.titleLoadRef", { reference: l.reference })}
            eyebrow={t("loads.eyebrowSingle")}
            badges={<StatusBadge status={l.status} />}
          />
          <Facts
            rows={[
              [
                t("loads.receivingSiteLabel"),
                <Link key="s" to={`/orgs/${orgId}/sites/${l.site_id}`}>
                  {site.data?.name ?? t("projects.siteColFallback")}
                </Link>,
              ],
              [t("loads.receivedLabel"), formatDateTime(l.received_at)],
              [t("loads.notesLabel"), l.notes],
              [t("loads.updatedLabel"), formatDateTime(l.updated_at)],
            ]}
          />
          {canWrite && nextStates(LOAD, l.status).length > 0 ? (
            <Section title={t("common.statusLabel")}>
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
            stateLabel={localizeStatus(l.status)}
          />
          <MediaSection
            title={t("loads.documentsTitle")}
            target={{ loadId: l.id }}
            canUpload={canInspect}
            closedReason={null}
          />
        </>
      )}
    </Loaded>
  );
}
