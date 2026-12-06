import { zodResolver } from "@hookform/resolvers/zod";
import type { InfiniteData, UseInfiniteQueryResult } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router";
import { z } from "zod";

import type { Inspection } from "../../api/types";
import { StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { TextAreaField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { useI18n } from "../../i18n/I18nProvider";
import { can } from "../../lib/permissions";
import { blank } from "../common/format";
import { applyServerError, FormCard, FormError, FormGrid, PagedTable, Section } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { useCreateInspection, useInspections } from "./queries";

type Pages = UseInfiniteQueryResult<
  InfiniteData<{ items: Inspection[]; next_cursor: string | null }>
>;

export function InspectionsTable({ query }: { query: Pages }) {
  const { orgId } = useOrg();
  const { t, formatDateTime } = useI18n();
  return (
    <PagedTable
      query={query}
      caption={t("inspections.title")}
      rowKey={(i) => i.id}
      empty={{ title: t("inspections.emptyYet") }}
      columns={[
        {
          header: t("inspections.singleCol"),
          cell: (i) => (
            <Link to={`/orgs/${orgId}/inspections/${i.id}`}>
              {[i.level, i.zone_or_room].filter(Boolean).join(" · ") || t("inspections.singleCol")}
            </Link>
          ),
        },
        {
          header: t("inspections.workflowLabel"),
          cell: (i) =>
            i.context === "pre_demolition"
              ? t("inspections.workflowBefore")
              : t("inspections.workflowAfter"),
        },
        { header: t("common.statusLabel"), cell: (i) => <StatusBadge status={i.status} /> },
        { header: t("inspections.createdLabel"), cell: (i) => formatDateTime(i.created_at) },
      ]}
    />
  );
}

function buildSchema(t: ReturnType<typeof useI18n>["t"]) {
  return z.object({
    level: z.string().max(100, t("common.maxChars", { max: 100 })),
    zone_or_room: z.string().max(200, t("common.maxChars", { max: 200 })),
    location_note: z.string().max(1000, t("common.maxChars", { max: 1000 })),
  });
}
type Values = z.infer<ReturnType<typeof buildSchema>>;

function NewInspectionForm({
  parent,
  onDone,
}: {
  parent: { surveyId: string } | { loadId: string };
  onDone: () => void;
}) {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const toast = useToast();
  const navigate = useNavigate();
  const create = useCreateInspection(orgId, parent);
  const schema = useMemo(() => buildSchema(t), [t]);
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { level: "", zone_or_room: "", location_note: "" },
  });
  const err = formState.errors;
  const submit = handleSubmit(async (v) => {
    setFormError(null);
    try {
      const created = await create.mutateAsync({
        level: blank(v.level),
        zone_or_room: blank(v.zone_or_room),
        location_note: blank(v.location_note),
      });
      toast.push("info", t("inspections.createdToast"));
      void navigate(`/orgs/${orgId}/inspections/${created.id}`);
    } catch (e) {
      setFormError(applyServerError(e, setError, ["level", "zone_or_room", "location_note"]));
    }
  });
  return (
    <FormCard
      title={t("inspections.newButton")}
      onSubmit={(e) => void submit(e)}
      submit={t("inspections.createButton")}
      busy={create.isPending}
      onCancel={onDone}
    >
      <FormGrid>
        <TextField
          label={t("inspections.levelLabel")}
          error={err.level?.message}
          {...register("level")}
        />
        <TextField
          label={t("inspections.zoneLabel")}
          error={err.zone_or_room?.message}
          {...register("zone_or_room")}
        />
      </FormGrid>
      <TextAreaField
        label={t("inspections.locationNoteLabel")}
        error={err.location_note?.message}
        {...register("location_note")}
      />
      <FormError message={formError} />
    </FormCard>
  );
}

/** Inspections of one survey or incoming load, with a form to start another when allowed. */
export function InspectionsSection({
  parent,
  accepts,
  stateLabel,
  deferredNote,
}: {
  parent: { surveyId: string } | { loadId: string };
  /** Whether the parent's current state accepts new inspections. */
  accepts: boolean;
  stateLabel: string;
  deferredNote?: string;
}) {
  const { orgId, membership } = useOrg();
  const { t } = useI18n();
  const inspections = useInspections(orgId, parent);
  const [creating, setCreating] = useState(false);
  const canWrite = can(membership.role, "inspection.write");
  return (
    <Section title={t("inspections.title")}>
      {deferredNote ? (
        <p>{deferredNote}</p>
      ) : (
        <>
          {canWrite && accepts && !creating ? (
            <Button onClick={() => setCreating(true)}>{t("inspections.newButton")}</Button>
          ) : null}
          {canWrite && !accepts ? (
            <p>{t("inspections.closedParentNote", { status: stateLabel })}</p>
          ) : null}
          {creating ? (
            <NewInspectionForm parent={parent} onDone={() => setCreating(false)} />
          ) : null}
        </>
      )}
      <InspectionsTable query={inspections} />
    </Section>
  );
}
