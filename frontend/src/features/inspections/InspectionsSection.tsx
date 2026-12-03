import { zodResolver } from "@hookform/resolvers/zod";
import type { InfiniteData, UseInfiniteQueryResult } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router";
import { z } from "zod";

import type { Inspection } from "../../api/types";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { TextAreaField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useToast } from "../../components/Toasts";
import { can } from "../../lib/permissions";
import { blank, dateTime } from "../common/format";
import { applyServerError, FormCard, FormError, FormGrid, PagedTable, Section } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { useCreateInspection, useInspections } from "./queries";

type Pages = UseInfiniteQueryResult<
  InfiniteData<{ items: Inspection[]; next_cursor: string | null }>
>;

export function InspectionsTable({ query }: { query: Pages }) {
  const { orgId } = useOrg();
  return (
    <PagedTable
      query={query}
      caption="Inspections"
      rowKey={(i) => i.id}
      empty={{ title: "No inspections yet" }}
      columns={[
        {
          header: "Inspection",
          cell: (i) => (
            <Link to={`/orgs/${orgId}/inspections/${i.id}`}>
              {[i.level, i.zone_or_room].filter(Boolean).join(" · ") || "Inspection"}
            </Link>
          ),
        },
        {
          header: "Workflow",
          cell: (i) => (i.context === "pre_demolition" ? "Pre-demolition" : "Incoming load"),
        },
        { header: "Status", cell: (i) => <Badge>{i.status}</Badge> },
        { header: "Created", cell: (i) => dateTime(i.created_at) },
      ]}
    />
  );
}

const schema = z.object({
  level: z.string().max(100, "At most 100 characters"),
  zone_or_room: z.string().max(200, "At most 200 characters"),
  location_note: z.string().max(1000, "At most 1000 characters"),
});
type Values = z.infer<typeof schema>;

function NewInspectionForm({
  parent,
  onDone,
}: {
  parent: { surveyId: string } | { loadId: string };
  onDone: () => void;
}) {
  const { orgId } = useOrg();
  const toast = useToast();
  const navigate = useNavigate();
  const create = useCreateInspection(orgId, parent);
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
      toast.push("info", "Inspection created.");
      void navigate(`/orgs/${orgId}/inspections/${created.id}`);
    } catch (e) {
      setFormError(applyServerError(e, setError, ["level", "zone_or_room", "location_note"]));
    }
  });
  return (
    <FormCard
      title="New inspection"
      onSubmit={(e) => void submit(e)}
      submit="Create inspection"
      busy={create.isPending}
      onCancel={onDone}
    >
      <FormGrid>
        <TextField label="Level" error={err.level?.message} {...register("level")} />
        <TextField
          label="Zone or room"
          error={err.zone_or_room?.message}
          {...register("zone_or_room")}
        />
      </FormGrid>
      <TextAreaField
        label="Location note"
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
}: {
  parent: { surveyId: string } | { loadId: string };
  /** Whether the parent's current state accepts new inspections. */
  accepts: boolean;
  stateLabel: string;
}) {
  const { orgId, membership } = useOrg();
  const inspections = useInspections(orgId, parent);
  const [creating, setCreating] = useState(false);
  const canWrite = can(membership.role, "inspection.write");
  return (
    <Section title="Inspections">
      {canWrite && accepts && !creating ? (
        <Button onClick={() => setCreating(true)}>New inspection</Button>
      ) : null}
      {canWrite && !accepts ? <p>A {stateLabel} record accepts no new inspections.</p> : null}
      {creating ? <NewInspectionForm parent={parent} onDone={() => setCreating(false)} /> : null}
      <InspectionsTable query={inspections} />
    </Section>
  );
}
