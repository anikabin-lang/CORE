import { zodResolver } from "@hookform/resolvers/zod";
import type { InfiniteData, UseInfiniteQueryResult } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { Link, useNavigate, useSearchParams } from "react-router";
import { z } from "zod";

import type { Load } from "../../api/types";
import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SelectField, TextAreaField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { useI18n } from "../../i18n/I18nProvider";
import { LOAD } from "../../lib/lifecycle";
import { can } from "../../lib/permissions";
import { blank } from "../common/format";
import {
  applyServerError,
  Breadcrumbs,
  FormCard,
  FormError,
  FormGrid,
  PageHeader,
  PagedTable,
  Section,
} from "../common/ui";
import { useOrg } from "../organizations/OrgContext";
import { useProjectOptions } from "../projects/queries";
import { useSiteOptions } from "../sites/queries";

import { useCreateLoad, useLoads, type LoadStatus, type OriginKind } from "./queries";
import {
  checkWeighbridge,
  toWeighbridgeBody,
  WB_NAMES,
  wbDefaults,
  wbFields,
  WeighbridgeFields,
} from "./weighbridge";

type LoadPages = UseInfiniteQueryResult<
  InfiniteData<{ items: Load[]; next_cursor: string | null }>
>;

export function LoadsTable({ query }: { query: LoadPages }) {
  const { orgId } = useOrg();
  const { t, formatDateTime, localizeOrigin } = useI18n();
  return (
    <PagedTable
      query={query}
      caption={t("loads.title")}
      rowKey={(l) => l.id}
      empty={{
        title: t("loads.emptyTitle"),
        text: t("loads.emptyText"),
      }}
      columns={[
        {
          header: t("loads.referenceLabel"),
          cell: (l) => <Link to={`/orgs/${orgId}/loads/${l.id}`}>{l.reference}</Link>,
        },
        { header: t("loads.receivedLabel"), cell: (l) => formatDateTime(l.received_at) },
        { header: t("loads.originSection"), cell: (l) => localizeOrigin(l.origin.kind) },
        {
          header: t("loads.declaredMaterialLabel"),
          cell: (l) => l.origin.declared_material ?? t("common.noneDash"),
        },
        { header: t("common.statusLabel"), cell: (l) => <StatusBadge status={l.status} /> },
      ]}
    />
  );
}

const ORIGIN_KINDS: OriginKind[] = ["own_project", "external", "unknown"];
const ACTIVITIES = ["demolition", "construction", "renovation", "unknown"] as const;

function buildLoadSchema(t: ReturnType<typeof useI18n>["t"]) {
  const text = (max: number) => z.string().max(max, t("common.maxChars", { max }));
  return wbFields
    .extend({
      site_id: z.string().min(1, t("loads.chooseSiteError")),
      reference: z
        .string()
        .trim()
        .min(1, t("loads.enterRefError"))
        .max(100, t("common.maxChars", { max: 100 })),
      received_at: z.string(),
      notes: text(4000),
      kind: z.enum(["own_project", "external", "unknown"]),
      project_id: z.string(),
      org_name: text(300),
      site_address: text(1000),
      contact: text(300),
      external_ref: text(200),
      generator_registration_no: text(100),
      transport_document_no: text(100),
      vehicle_registration: text(50),
      haulier: text(300),
      declared_material: text(300),
      declared_source_activity: z.enum(ACTIVITIES),
      declared_by: text(300),
      withWeighbridge: z.boolean(),
    })
    .superRefine((v, ctx) => {
      if (v.kind === "own_project" && v.project_id === "") {
        ctx.addIssue({
          code: "custom",
          path: ["project_id"],
          message: t("loads.chooseProjectError"),
        });
      }
      if (v.withWeighbridge) checkWeighbridge(v, ctx, t);
    });
}
type Values = z.infer<ReturnType<typeof buildLoadSchema>>;
const FIELDS = [
  "site_id",
  "reference",
  "received_at",
  "notes",
  "kind",
  "project_id",
  "org_name",
  "site_address",
  "contact",
  "external_ref",
  "generator_registration_no",
  "transport_document_no",
  "vehicle_registration",
  "haulier",
  "declared_material",
  "declared_source_activity",
  "declared_by",
  ...WB_NAMES,
];
const rename = (f: string) => f.replace(/^(origin|weighbridge)\./, "");

/** The request body for a new load, from what the form holds. */
function buildLoadBody(v: Values) {
  return {
    site_id: v.site_id,
    reference: v.reference,
    received_at: v.received_at ? new Date(v.received_at).toISOString() : null,
    notes: blank(v.notes),
    origin: {
      kind: v.kind,
      project_id: v.kind === "own_project" ? v.project_id : null,
      org_name: blank(v.org_name),
      site_address: blank(v.site_address),
      contact: blank(v.contact),
      external_ref: blank(v.external_ref),
      generator_registration_no: blank(v.generator_registration_no),
      transport_document_no: blank(v.transport_document_no),
      vehicle_registration: blank(v.vehicle_registration),
      haulier: blank(v.haulier),
      declared_material: blank(v.declared_material),
      declared_source_activity: v.declared_source_activity,
      declared_by: blank(v.declared_by),
    },
    weighbridge: v.withWeighbridge ? toWeighbridgeBody(v) : null,
  };
}

function NewLoadForm({ defaultSite, onDone }: { defaultSite: string; onDone: () => void }) {
  const { orgId } = useOrg();
  const { t, localizeSiteKind, localizeOrigin, localizeActivity } = useI18n();
  const toast = useToast();
  const navigate = useNavigate();
  const sites = useSiteOptions(orgId);
  const create = useCreateLoad(orgId);
  const loadSchema = useMemo(() => buildLoadSchema(t), [t]);
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, control, formState } = useForm<Values>({
    resolver: zodResolver(loadSchema),
    defaultValues: {
      ...wbDefaults,
      site_id: defaultSite,
      reference: "",
      received_at: "",
      notes: "",
      kind: "unknown",
      project_id: "",
      org_name: "",
      site_address: "",
      contact: "",
      external_ref: "",
      generator_registration_no: "",
      transport_document_no: "",
      vehicle_registration: "",
      haulier: "",
      declared_material: "",
      declared_source_activity: "unknown",
      declared_by: "",
      withWeighbridge: false,
    },
  });
  const kind = useWatch({ control, name: "kind" });
  const withWb = useWatch({ control, name: "withWeighbridge" });
  const wbMode = useWatch({ control, name: "mode" });
  const projects = useProjectOptions(orgId, kind === "own_project");
  const fieldError = (name: keyof Values) => formState.errors[name]?.message;

  const submit = handleSubmit(async (v) => {
    setFormError(null);
    try {
      const created = await create.mutateAsync(buildLoadBody(v));
      toast.push("info", t("loads.createdToast", { reference: v.reference }));
      void navigate(`/orgs/${orgId}/loads/${created.id}`);
    } catch (e) {
      setFormError(applyServerError(e, setError, FIELDS, rename));
    }
  });

  return (
    <FormCard
      title={t("loads.newTitle")}
      onSubmit={(e) => void submit(e)}
      submit={t("loads.createButton")}
      busy={create.isPending}
      onCancel={onDone}
    >
      <FormGrid>
        <SelectField
          label={t("loads.receivingSiteLabel")}
          error={fieldError("site_id")}
          {...register("site_id")}
        >
          <option value="">{t("common.chooseSiteOption")}</option>
          {sites.data?.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} ({localizeSiteKind(s.kind)})
            </option>
          ))}
        </SelectField>
        <TextField
          label={t("loads.loadRefFieldLabel")}
          error={fieldError("reference")}
          {...register("reference")}
        />
        <TextField
          label={t("loads.receivedAtDefaultLabel")}
          type="datetime-local"
          error={fieldError("received_at")}
          {...register("received_at")}
        />
      </FormGrid>
      <TextAreaField
        label={t("loads.notesLabel")}
        error={fieldError("notes")}
        {...register("notes")}
      />

      <fieldset>
        <legend>{t("loads.originSection")}</legend>
        <p>{t("loads.originDeclarativeNote")}</p>
        <FormGrid>
          <SelectField
            label={t("loads.originKindLabel")}
            error={fieldError("kind")}
            {...register("kind")}
          >
            {ORIGIN_KINDS.map((k) => (
              <option key={k} value={k}>
                {localizeOrigin(k)}
              </option>
            ))}
          </SelectField>
          {kind === "own_project" ? (
            <SelectField
              label={t("loads.projectLabel")}
              error={fieldError("project_id")}
              {...register("project_id")}
            >
              <option value="">{t("common.chooseProjectOption")}</option>
              {projects.data?.items.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </SelectField>
          ) : null}
          <TextField
            label={t("loads.declaredMaterialLabel")}
            error={fieldError("declared_material")}
            {...register("declared_material")}
          />
          <SelectField
            label={t("loads.sourceActivityLabel")}
            error={fieldError("declared_source_activity")}
            {...register("declared_source_activity")}
          >
            {ACTIVITIES.map((a) => (
              <option key={a} value={a}>
                {localizeActivity(a)}
              </option>
            ))}
          </SelectField>
          <TextField
            label={t("loads.declaredByLabel")}
            error={fieldError("declared_by")}
            {...register("declared_by")}
          />
          <TextField
            label={t("loads.orgShort")}
            error={fieldError("org_name")}
            {...register("org_name")}
          />
          <TextField
            label={t("loads.contactLabel")}
            error={fieldError("contact")}
            {...register("contact")}
          />
          <TextField
            label={t("loads.haulierLabel")}
            error={fieldError("haulier")}
            {...register("haulier")}
          />
          <TextField
            label={t("loads.vehicleRegLabel")}
            error={fieldError("vehicle_registration")}
            {...register("vehicle_registration")}
          />
          <TextField
            label={t("loads.transportDocLabel")}
            error={fieldError("transport_document_no")}
            {...register("transport_document_no")}
          />
          <TextField
            label={t("loads.generatorRegLabel")}
            error={fieldError("generator_registration_no")}
            {...register("generator_registration_no")}
          />
          <TextField
            label={t("loads.externalRefLabel")}
            error={fieldError("external_ref")}
            {...register("external_ref")}
          />
        </FormGrid>
        <TextAreaField
          label={t("loads.siteAddressShort")}
          error={fieldError("site_address")}
          {...register("site_address")}
        />
      </fieldset>

      <fieldset>
        <legend>{t("loads.weighbridgeMeasuredLegend")}</legend>
        <label>
          <input type="checkbox" {...register("withWeighbridge")} />{" "}
          {t("loads.recordTicketNowCheck")}
        </label>
        {withWb ? (
          <WeighbridgeFields register={register} errors={formState.errors} mode={wbMode} />
        ) : null}
      </fieldset>
      <FormError message={formError} />
    </FormCard>
  );
}

const STATUSES = Object.keys(LOAD) as LoadStatus[];

export function LoadsPage() {
  const { orgId, membership } = useOrg();
  const { t, localizeStatus, localizeOrigin } = useI18n();
  const [params, setParams] = useSearchParams();
  const status = STATUSES.find((s) => s === params.get("status"));
  const originKind = ORIGIN_KINDS.find((k) => k === params.get("origin_kind"));
  const siteId = params.get("site_id") ?? undefined;
  const loads = useLoads(orgId, {
    ...(status ? { status } : {}),
    ...(originKind ? { originKind } : {}),
    ...(siteId ? { siteId } : {}),
  });
  const [creating, setCreating] = useState(false);
  const canWrite = can(membership.role, "load.write");

  const setFilter = (name: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    setParams(next);
  };

  return (
    <>
      <Breadcrumbs items={[{ label: t("loads.title") }]} />
      <PageHeader
        title={t("loads.title")}
        eyebrow={t("loads.listEyebrow")}
        description={t("loads.listDescription")}
        actions={
          canWrite && !creating ? (
            <Button onClick={() => setCreating(true)}>{t("loads.newButtonShort")}</Button>
          ) : null
        }
      />
      {creating ? (
        <NewLoadForm defaultSite={siteId ?? ""} onDone={() => setCreating(false)} />
      ) : null}
      <Section title={t("common.filterTitle")}>
        <FormGrid>
          <SelectField
            label={t("common.statusLabel")}
            value={status ?? ""}
            onChange={(e) => setFilter("status", e.target.value)}
          >
            <option value="">{t("projects.allStatuses")}</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {localizeStatus(s)}
              </option>
            ))}
          </SelectField>
          <SelectField
            label={t("loads.originSection")}
            value={originKind ?? ""}
            onChange={(e) => setFilter("origin_kind", e.target.value)}
          >
            <option value="">{t("loads.anyOriginOption")}</option>
            {ORIGIN_KINDS.map((k) => (
              <option key={k} value={k}>
                {localizeOrigin(k)}
              </option>
            ))}
          </SelectField>
        </FormGrid>
        {siteId ? (
          <p>
            {t("loads.oneSiteLoadsFilter")} <Link to="?">{t("loads.showAllLoads")}</Link>
          </p>
        ) : null}
      </Section>
      <LoadsTable query={loads} />
    </>
  );
}
