import { useState } from "react";

import { Badge, type Tone } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SourceBadge } from "../../components/MockBadge";
import { TextField } from "../../components/TextField";
import { blank, dateTime } from "../common/format";
import { ActionError } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { BoxFields } from "./BoxFields";
import {
  LABEL_PATTERN,
  STATE_TEXT,
  boxError,
  currentLabel,
  fractionsOf,
  humanLabel,
  percent,
  shapesOf,
  type Box,
  type Fraction,
  type OverlayState,
} from "./geometry";
import {
  usePredictionReviews,
  useReviewPrediction,
  type Prediction,
  type PredictionReviewBody,
} from "./queries";
import styles from "./review.module.css";
import { classOf } from "./taxonomy";

const TONE: Record<OverlayState, Tone> = {
  unreviewed: "neutral",
  accepted: "success",
  corrected: "warning",
  rejected: "danger",
  added: "info",
};

const DECISION_TEXT: Record<string, string> = {
  accepted: "Accepted",
  corrected: "Corrected",
  rejected: "Rejected",
  added: "Added",
};

const TYPE_TEXT: Record<Prediction["type"], string> = {
  instance: "Object",
  region: "Material region",
  composition: "Composition",
};

/** Class fractions as bars. A share of what is visible, never a weight. */
export function Fractions({ items, basis }: { items: Fraction[]; basis: string | null }) {
  return (
    <div>
      <p className={styles.small}>
        {basis === "visible_area_fraction"
          ? "Share of the visible material in this photograph. Not a weight or a volume."
          : `Basis: ${basis ?? "not stated"}. Not a weight or a volume.`}
      </p>
      <ul className={styles.fractions}>
        {items.map((c) => (
          <li key={c.label}>
            <span className={styles.fractionLabel}>{humanLabel(c.label)}</span>
            <span className={styles.bar} aria-hidden="true">
              <span style={{ width: percent(Math.min(Math.max(c.fraction, 0), 1)) }} />
            </span>
            <span className={styles.mono}>{percent(c.fraction)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function History({ prediction }: { prediction: Prediction }) {
  const { orgId } = useOrg();
  const [open, setOpen] = useState(false);
  const reviews = usePredictionReviews(orgId, prediction.id, open);
  // Newest first: the first entry is the current review.
  const items = [...(reviews.data ?? [])].sort((a, b) => b.created_at.localeCompare(a.created_at));
  return (
    <details className={styles.history} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Review history</summary>
      {reviews.isPending && open ? <p className={styles.small}>Loading…</p> : null}
      <ActionError error={reviews.error} />
      {reviews.isSuccess && items.length === 0 ? (
        <p className={styles.small}>No reviews yet.</p>
      ) : null}
      {items.length > 0 ? (
        <ol className={styles.historyList} aria-label="Reviews, newest first">
          {items.map((r, i) => (
            <li key={r.id}>
              <strong>{DECISION_TEXT[r.decision] ?? r.decision}</strong>
              {i === 0 ? (
                <Badge tone="info">Current</Badge>
              ) : (
                <Badge tone="muted">Superseded</Badge>
              )}
              <span className={styles.mono}>{dateTime(r.created_at)}</span>
              {r.corrected_label ? <span>Label: {humanLabel(r.corrected_label)}</span> : null}
              {r.corrected_payload?.["bbox"] ? <span>Box changed</span> : null}
              {r.corrected_payload?.["components"] ? <span>Fractions changed</span> : null}
              {r.comment ? <q>{r.comment}</q> : null}
            </li>
          ))}
        </ol>
      ) : null}
      <p className={styles.small}>
        Reviews are kept in full and never edited; the newest one decides the current state. The
        prediction itself never changes.
      </p>
    </details>
  );
}

function CorrectionForm({
  prediction,
  labels,
  taxonomy,
  submit,
  busy,
  onCancel,
}: {
  prediction: Prediction;
  labels: string[];
  taxonomy: string;
  submit: (body: PredictionReviewBody) => void;
  busy: boolean;
  onCancel: () => void;
}) {
  const shapes = shapesOf(prediction);
  const startBox = shapes.correctedBox ?? shapes.box;
  const start = currentLabel(prediction) ?? "";
  const fr = fractionsOf(prediction);
  const [label, setLabel] = useState(start);
  const [box, setBox] = useState<Box | null>(startBox);
  const [fractions, setFractions] = useState<Fraction[]>(fr.corrected ?? fr.model);
  const [comment, setComment] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const listId = `labels-${prediction.id}`;

  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const body: PredictionReviewBody = { decision: "corrected" };
    if (prediction.type === "composition") {
      const total = fractions.reduce((sum, c) => sum + c.fraction, 0);
      if (fractions.some((c) => !(c.fraction >= 0 && c.fraction <= 1)) || total > 1.001) {
        return setProblem("Each share is 0–100% and together they cannot exceed 100%.");
      }
      body.corrected_geometry = { components: fractions };
    } else {
      // The newest review is the whole current state (reviews are not merged), so a
      // correction repeats every difference from the model, not only today's change.
      const trimmed = label.trim();
      const instanceBox = prediction.type === "instance" ? box : null;
      const same = (a: Box | null, b: Box | null) => JSON.stringify(a) === JSON.stringify(b);
      if (
        trimmed === start &&
        same(instanceBox, prediction.type === "instance" ? startBox : null)
      ) {
        return setProblem(
          prediction.type === "instance"
            ? "Change the label or the box before saving a correction."
            : "Change the label before saving a correction.",
        );
      }
      if (!LABEL_PATTERN.test(trimmed)) {
        return setProblem(
          "Use the label code: lower-case letters, digits, '_', '.' or '-', starting with a letter.",
        );
      }
      if (trimmed !== (prediction.label ?? "")) body.corrected_label = trimmed;
      if (instanceBox) {
        const err = boxError(instanceBox);
        if (err) return setProblem(err);
        if (!same(instanceBox, shapes.box)) body.corrected_geometry = { bbox: instanceBox };
      }
      if (!body.corrected_label && !body.corrected_geometry) {
        return setProblem(
          "This matches what the model predicted. Accept the prediction instead of correcting it.",
        );
      }
    }
    const c = blank(comment);
    if (c) body.comment = c;
    setProblem(null);
    submit(body);
  };

  return (
    <form
      className={styles.correction}
      aria-label="Correct prediction"
      onSubmit={onSubmit}
      noValidate
    >
      {prediction.type === "composition" ? (
        <fieldset className={styles.fieldset}>
          <legend>Shares of the visible area (%)</legend>
          {fractions.map((c, i) => (
            <TextField
              key={c.label}
              label={humanLabel(c.label)}
              type="number"
              inputMode="decimal"
              min={0}
              max={100}
              step={0.1}
              value={Math.round(c.fraction * 1000) / 10}
              onChange={(e) =>
                setFractions((all) =>
                  all.map((x, j) =>
                    j === i ? { ...x, fraction: Number(e.target.value) / 100 } : x,
                  ),
                )
              }
            />
          ))}
          <p className={styles.small}>Classes that are not listed cannot be added here yet.</p>
        </fieldset>
      ) : (
        <>
          <TextField
            label="Corrected label"
            value={label}
            list={listId}
            autoComplete="off"
            spellCheck={false}
            onChange={(e) => setLabel(e.target.value)}
          />
          <datalist id={listId}>
            {labels.map((l) => (
              <option key={l} value={l} />
            ))}
          </datalist>
          <p className={styles.small}>
            The API does not publish the taxonomy&apos;s label list yet. The server checks the label
            against {taxonomy}; labels seen on this photograph are suggested.
          </p>
          {prediction.type === "instance" && box ? (
            <BoxFields legend="Corrected box (0–1 of the image)" box={box} onChange={setBox} />
          ) : null}
          {prediction.type === "region" ? (
            <p className={styles.small}>
              Redrawing a region&apos;s outline is not available here yet. Correct its label, or
              reject it and add the missed region instead.
            </p>
          ) : null}
        </>
      )}
      <TextField
        label="Comment (optional)"
        value={comment}
        maxLength={2000}
        onChange={(e) => setComment(e.target.value)}
      />
      {problem ? (
        <p role="alert" className={styles.error}>
          {problem}
        </p>
      ) : null}
      <div className={styles.buttons}>
        <Button type="submit" busy={busy}>
          Save correction
        </Button>
        <Button variant="secondary" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function ReviewControls({
  prediction,
  labels,
  taxonomy,
}: {
  prediction: Prediction;
  labels: string[];
  taxonomy: string;
}) {
  const { orgId } = useOrg();
  const review = useReviewPrediction(orgId, prediction.id);
  const [correcting, setCorrecting] = useState(false);
  const decide = (decision: "accepted" | "rejected") => review.mutate({ decision });
  const pending = review.isPending ? review.variables?.decision : null;
  return (
    <div className={styles.controls}>
      {!correcting ? (
        <div className={styles.buttons} role="group" aria-label="Review this prediction">
          <Button
            busy={pending === "accepted"}
            disabled={review.isPending}
            onClick={() => decide("accepted")}
          >
            Accept
          </Button>
          <Button
            variant="secondary"
            disabled={review.isPending}
            onClick={() => setCorrecting(true)}
          >
            Correct
          </Button>
          <Button
            variant="danger"
            busy={pending === "rejected"}
            disabled={review.isPending}
            onClick={() => decide("rejected")}
          >
            Reject
          </Button>
        </div>
      ) : (
        <CorrectionForm
          prediction={prediction}
          labels={labels}
          taxonomy={taxonomy}
          busy={review.isPending}
          onCancel={() => setCorrecting(false)}
          submit={(body) => review.mutate(body, { onSuccess: () => setCorrecting(false) })}
        />
      )}
      <ActionError error={review.error} />
    </div>
  );
}

/** One prediction: what the model said, what a reviewer decided, and the controls. */
export function PredictionCard({
  mark,
  prediction: p,
  canReview,
  labels,
}: {
  mark: string;
  prediction: Prediction;
  canReview: boolean;
  labels: string[];
}) {
  const state = p.review_status;
  const corrected = p.current_review?.decision === "corrected" ? p.current_review : null;
  const fr = fractionsOf(p);
  const taxonomy = `${p.taxonomy.id} ${p.taxonomy.version}`;
  // The real model's classes have display names, and one of them is not a material.
  const nameOf = (label: string | null) => classOf(p, label)?.name ?? humanLabel(label);
  const kind =
    p.type === "region" && classOf(p, p.label)?.material === false
      ? "Region (not a material)"
      : TYPE_TEXT[p.type];
  const title = p.type === "composition" ? "Composition" : nameOf(currentLabel(p));
  return (
    <article
      className={`${styles.card} ${styles[`card_${state}`]}`}
      aria-label={`${mark} ${title}`}
    >
      <header className={styles.cardHead}>
        <span className={`${styles.cardMark} ${styles[`marker_${state}`]}`} aria-hidden="true">
          {mark}
        </span>
        <h4>{title}</h4>
        <SourceBadge source={p.source} />
        <Badge tone={TONE[state]}>{state === "unreviewed" ? "Not reviewed" : state}</Badge>
      </header>
      <p className={styles.stateText}>{STATE_TEXT[state]}.</p>
      <dl className={styles.meta}>
        <div>
          <dt>Predicted</dt>
          <dd>
            {kind}
            {p.label ? `: ${nameOf(p.label)}` : ""}
            {p.confidence !== null ? ` · model confidence ${percent(p.confidence)}` : ""}
            {p.area_fraction !== null && p.area_fraction !== undefined
              ? ` · ${percent(p.area_fraction)} of the image`
              : ""}
          </dd>
        </div>
        {corrected ? (
          <div>
            <dt>Reviewer&apos;s correction</dt>
            <dd>
              {corrected.corrected_label ? `Label ${humanLabel(corrected.corrected_label)}` : ""}
              {corrected.corrected_payload?.["bbox"] ? " · box redrawn" : ""}
              {corrected.corrected_payload?.["components"] ? " · shares changed" : ""}
            </dd>
          </div>
        ) : null}
        {p.current_review ? (
          <div>
            <dt>Reviewed</dt>
            <dd>{dateTime(p.current_review.created_at)}</dd>
          </div>
        ) : null}
        <div>
          <dt>Model</dt>
          <dd className={styles.mono}>
            {p.model.name} {p.model.version} · {taxonomy}
          </dd>
        </div>
      </dl>
      {p.type === "composition" ? (
        <>
          <h5 className={styles.subhead}>Predicted by the model</h5>
          <Fractions items={fr.model} basis={stringOr(p.composition?.["basis"])} />
          {fr.corrected ? (
            <>
              <h5 className={styles.subhead}>Corrected by a reviewer</h5>
              <Fractions items={fr.corrected} basis={stringOr(p.composition?.["basis"])} />
            </>
          ) : null}
        </>
      ) : null}
      {canReview ? <ReviewControls prediction={p} labels={labels} taxonomy={taxonomy} /> : null}
      <History prediction={p} />
    </article>
  );
}

const stringOr = (v: unknown) => (typeof v === "string" ? v : null);
