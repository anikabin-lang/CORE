import { useEffect, useId, useRef, useState } from "react";

import { Badge, StatusBadge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { SourceBadge } from "../../components/MockBadge";
import { TextField } from "../../components/TextField";
import { useI18n } from "../../i18n/I18nProvider";
import { ActionError } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { BoxFields } from "./BoxFields";
import {
  asBox,
  boxError,
  clampBox,
  currentLabel,
  describeMaskExtent,
  fractionsOf,
  humanLabel,
  LABEL_PATTERN,
  percent,
  stateOf,
  stateText,
  type Box,
  type ExtentBox,
  type Fraction,
} from "./geometry";
import type { DecodedMask } from "./maskCache";
import {
  usePredictionReviews,
  useReviewPrediction,
  type Prediction,
  type PredictionReviewBody,
} from "./queries";
import styles from "./review.module.css";
import { classOf, isSegmentationTaxonomy, taxonomyClasses } from "./taxonomy";

function asExtent(raw: unknown): ExtentBox | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  if (
    typeof r["x"] === "number" &&
    typeof r["y"] === "number" &&
    typeof r["w"] === "number" &&
    typeof r["h"] === "number"
  ) {
    return { x: r["x"], y: r["y"], w: r["w"], h: r["h"] };
  }
  return null;
}

export function Fractions({ items, basis }: { items: Fraction[]; basis: string }) {
  const { t } = useI18n();
  const friendlyName = (code: string | null | undefined) =>
    classOf(code, t)?.name ?? humanLabel(code);
  const basisLabel =
    basis === "visible_area_fraction"
      ? t("review.compositionBasisHint")
      : basis.replaceAll("_", " ");
  return (
    <>
      <p className={styles.small}>{basisLabel}</p>
      <ul className={styles.fractions}>
        {items.map((c) => {
          const cls = classOf(c.label, t);
          return (
            <li key={c.label}>
              <span className={styles.fractionLabel}>{friendlyName(c.label)}</span>
              <span className={styles.bar} aria-hidden="true">
                <span
                  style={{
                    width: `${Math.min(100, Math.max(0, c.fraction * 100))}%`,
                    ...(cls ? { backgroundColor: cls.colour } : {}),
                  }}
                />
              </span>
              <span>{percent(c.fraction)}</span>
            </li>
          );
        })}
      </ul>
    </>
  );
}

function History({ predictionId }: { predictionId: string }) {
  const { orgId } = useOrg();
  const { t, formatDateTime } = useI18n();
  const [open, setOpen] = useState(false);
  const reviews = usePredictionReviews(orgId, predictionId, open);
  const friendlyName = (code: string | null | undefined) =>
    classOf(code, t)?.name ?? humanLabel(code);
  const decisionWord = (decision: string) => {
    if (
      decision === "accepted" ||
      decision === "corrected" ||
      decision === "uncertain" ||
      decision === "rejected" ||
      decision === "added"
    ) {
      return t(`review.decisions.${decision}`);
    }
    return decision;
  };
  return (
    <details className={styles.history} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{t("review.reviewHistorySummary")}</summary>
      {reviews.isPending ? <p className={styles.small}>{t("review.loadingHistory")}</p> : null}
      {reviews.isError ? <ActionError error={reviews.error} /> : null}
      {reviews.data && reviews.data.length === 0 ? (
        <p className={styles.small}>{t("review.noReviewsYet")}</p>
      ) : null}
      {reviews.data && reviews.data.length > 0 ? (
        <ol className={styles.historyList} aria-label={t("review.reviewsListAria")}>
          {reviews.data.map((r, i) => (
            <li key={r.id}>
              <strong>{decisionWord(r.decision)}</strong>
              {i === 0 ? <Badge tone="info">{t("review.currentBadge")}</Badge> : null}
              {r.corrected_label ? <span>{friendlyName(r.corrected_label)}</span> : null}
              {r.comment ? <span>“{r.comment}”</span> : null}
              <span className={styles.mono}>{formatDateTime(r.created_at)}</span>
            </li>
          ))}
        </ol>
      ) : null}
    </details>
  );
}

function SegmentationCorrectionForm({
  prediction,
  onSave,
  onCancel,
  busy,
  error,
}: {
  prediction: Prediction;
  onSave: (body: PredictionReviewBody) => void;
  onCancel: () => void;
  busy: boolean;
  error: unknown;
}) {
  const { t } = useI18n();
  const initialLabel = currentLabel(prediction) ?? "";
  const [label, setLabel] = useState(initialLabel);
  const [comment, setComment] = useState("");
  const classes = taxonomyClasses(t);

  return (
    <form
      className={styles.correction}
      aria-label={t("review.correctMaterialCategoryAria")}
      onSubmit={(e) => {
        e.preventDefault();
        if (!label) return;
        const note = comment.trim();
        onSave({
          decision: "corrected",
          corrected_label: label,
          ...(note ? { comment: note } : {}),
        });
      }}
    >
      <fieldset className={styles.fieldset}>
        <legend>{t("review.chooseCorrectClass")}</legend>
        <div className={styles.taxonomyChoiceGrid}>
          {classes.map((cls) => (
            <label
              key={cls.code}
              className={`${styles.taxonomyOption} ${label === cls.code ? styles.taxonomyOptionSelected : ""}`}
            >
              <input
                type="radio"
                name={`correct-${prediction.id}`}
                value={cls.code}
                checked={label === cls.code}
                onChange={() => setLabel(cls.code)}
              />
              <span
                className={styles.swatch}
                style={{ backgroundColor: cls.colour }}
                aria-hidden="true"
              />
              <span className={styles.taxonomyOptionText}>
                <strong>{cls.name}</strong>
                {cls.note ? <small className={styles.classNote}>{cls.note}</small> : null}
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <TextField
        label={t("review.commentOptional")}
        value={comment}
        maxLength={2000}
        onChange={(e) => setComment(e.target.value)}
      />
      <ActionError error={error} />
      <div className={styles.buttons}>
        <Button type="submit" busy={busy} disabled={!label}>
          {t("review.saveCorrection")}
        </Button>
        <Button variant="secondary" onClick={onCancel}>
          {t("common.cancel")}
        </Button>
      </div>
    </form>
  );
}

function TechnicalCorrectionForm({
  prediction,
  onSave,
  onCancel,
  busy,
  error,
}: {
  prediction: Prediction;
  onSave: (body: PredictionReviewBody) => void;
  onCancel: () => void;
  busy: boolean;
  error: unknown;
}) {
  const { t } = useI18n();
  const initialLabel = currentLabel(prediction) ?? "";
  const initialBox = clampBox(
    asBox(prediction.current_review?.corrected_payload?.["bbox"]) ??
      asBox(prediction.bbox) ?? { x: 0.2, y: 0.25, w: 0.5, h: 0.5 },
  );
  const [label, setLabel] = useState(initialLabel);
  const [box, setBox] = useState<Box>(initialBox);
  const [comment, setComment] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const classesId = useId();
  const labels = taxonomyClasses(t);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = label.trim();
    if (prediction.type !== "composition" && !LABEL_PATTERN.test(cleaned)) {
      setFormError(t("review.labelRuleErr"));
      return;
    }
    if (prediction.type === "instance") {
      const msg = boxError(box, t);
      if (msg) {
        setFormError(msg);
        return;
      }
    }
    setFormError(null);
    const note = comment.trim();
    onSave({
      decision: "corrected",
      ...(prediction.type === "composition" ? {} : { corrected_label: cleaned }),
      ...(prediction.type === "instance" ? { corrected_geometry: { bbox: box } } : {}),
      ...(note ? { comment: note } : {}),
    });
  };

  return (
    <form
      className={styles.correction}
      aria-label={t("review.correctPredictionAria")}
      onSubmit={submit}
    >
      {prediction.type !== "composition" ? (
        <>
          <TextField
            label={t("review.correctedLabelField")}
            value={label}
            list={classesId}
            maxLength={100}
            onChange={(e) => setLabel(e.target.value)}
            required
          />
          <datalist id={classesId}>
            {labels.map((c) => (
              <option key={c.code} value={c.code}>
                {c.name}
              </option>
            ))}
          </datalist>
        </>
      ) : null}
      {prediction.type === "instance" ? (
        <BoxFields box={box} onChange={setBox} legend={t("review.correctedBoxLegend")} />
      ) : null}
      {prediction.type === "region" ? (
        <p className={styles.small}>{t("review.redrawNotAvailable")}</p>
      ) : null}
      <TextField
        label={t("review.commentOptional")}
        value={comment}
        maxLength={2000}
        onChange={(e) => setComment(e.target.value)}
      />
      {formError ? (
        <p role="alert" className={styles.error}>
          {formError}
        </p>
      ) : null}
      <ActionError error={error} />
      <div className={styles.buttons}>
        <Button type="submit" busy={busy}>
          {t("review.saveCorrection")}
        </Button>
        <Button variant="secondary" onClick={onCancel}>
          {t("common.cancel")}
        </Button>
      </div>
    </form>
  );
}

function CommentDecisionForm({
  title,
  submitLabel,
  placeholder,
  variant = "secondary",
  busy,
  error,
  onSubmit,
  onCancel,
}: {
  title: string;
  submitLabel: string;
  placeholder: string;
  variant?: "primary" | "secondary" | "danger";
  busy: boolean;
  error: unknown;
  onSubmit: (comment: string | undefined) => void;
  onCancel: () => void;
}) {
  const { t } = useI18n();
  const [comment, setComment] = useState("");
  return (
    <form
      className={styles.correction}
      aria-label={title}
      onSubmit={(e) => {
        e.preventDefault();
        const note = comment.trim();
        onSubmit(note || undefined);
      }}
    >
      <TextField
        label={t("review.commentOptional")}
        placeholder={placeholder}
        value={comment}
        maxLength={2000}
        onChange={(e) => setComment(e.target.value)}
      />
      <ActionError error={error} />
      <div className={styles.buttons}>
        <Button type="submit" variant={variant} busy={busy}>
          {submitLabel}
        </Button>
        <Button variant="secondary" onClick={onCancel}>
          {t("common.cancel")}
        </Button>
      </div>
    </form>
  );
}

type ActiveForm = null | "correct" | "uncertain" | "reject";

function ReviewControls({ prediction }: { prediction: Prediction }) {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const review = useReviewPrediction(orgId, prediction.id);
  const [activeForm, setActiveForm] = useState<ActiveForm>(null);
  const isSegmentation = isSegmentationTaxonomy(
    prediction.taxonomy.id,
    prediction.taxonomy.version,
  );
  const canCorrect = prediction.type !== "composition";

  const send = (body: PredictionReviewBody) =>
    review.mutate(body, {
      onSuccess: () => setActiveForm(null),
    });

  return (
    <div className={styles.controls}>
      <div className={styles.buttons}>
        <Button
          variant="primary"
          busy={review.isPending && review.variables?.decision === "accepted"}
          onClick={() => {
            setActiveForm(null);
            send({ decision: "accepted" });
          }}
        >
          {t("review.confirmButton")}
        </Button>
        {canCorrect ? (
          <Button
            variant="secondary"
            onClick={() => setActiveForm((f) => (f === "correct" ? null : "correct"))}
          >
            {isSegmentation ? t("review.correctMaterialButton") : t("review.correctButton")}
          </Button>
        ) : null}
        <Button
          variant="secondary"
          busy={review.isPending && review.variables?.decision === "uncertain"}
          onClick={() => setActiveForm((f) => (f === "uncertain" ? null : "uncertain"))}
        >
          {t("review.markUncertainButton")}
        </Button>
        <Button
          variant="danger"
          busy={review.isPending && review.variables?.decision === "rejected"}
          onClick={() => setActiveForm((f) => (f === "reject" ? null : "reject"))}
        >
          {t("review.rejectButton")}
        </Button>
      </div>

      {activeForm === null ? <ActionError error={review.error} /> : null}

      {activeForm === "correct" ? (
        isSegmentation ? (
          <SegmentationCorrectionForm
            prediction={prediction}
            busy={review.isPending}
            error={review.error}
            onSave={send}
            onCancel={() => setActiveForm(null)}
          />
        ) : (
          <TechnicalCorrectionForm
            prediction={prediction}
            busy={review.isPending}
            error={review.error}
            onSave={send}
            onCancel={() => setActiveForm(null)}
          />
        )
      ) : null}

      {activeForm === "uncertain" ? (
        <CommentDecisionForm
          title={t("review.markUncertainTitle")}
          submitLabel={t("review.saveUncertain")}
          placeholder={t("review.uncertainPlaceholder")}
          busy={review.isPending}
          error={review.error}
          onSubmit={(comment) => send({ decision: "uncertain", ...(comment ? { comment } : {}) })}
          onCancel={() => setActiveForm(null)}
        />
      ) : null}

      {activeForm === "reject" ? (
        <CommentDecisionForm
          title={t("review.rejectTitle")}
          submitLabel={t("review.confirmReject")}
          placeholder={t("review.rejectPlaceholder")}
          variant="danger"
          busy={review.isPending}
          error={review.error}
          onSubmit={(comment) => send({ decision: "rejected", ...(comment ? { comment } : {}) })}
          onCancel={() => setActiveForm(null)}
        />
      ) : null}
    </div>
  );
}

/**
 * Detailed material analysis & human review card. Never invents or renders
 * confidence scores, physical weight, or unbacked instance counts.
 */
export function PredictionCard({
  prediction: p,
  mark,
  canReview,
  decodedMask,
  materialShare,
  selected = false,
  onSelect,
}: {
  prediction: Prediction;
  mark: string;
  canReview: boolean;
  labels?: string[];
  decodedMask?: DecodedMask;
  materialShare?: number | null;
  selected?: boolean;
  onSelect?: () => void;
}) {
  const { t, formatNumber } = useI18n();
  const cardRef = useRef<HTMLElement>(null);
  const state = stateOf(p);
  const current = currentLabel(p);
  const cls = classOf(current, t);
  const friendlyName = (code: string | null | undefined) =>
    classOf(code, t)?.name ?? humanLabel(code);
  const isContainer = cls ? !cls.material : current === "container";
  const heading = p.type === "composition" ? t("review.materialMixHeading") : friendlyName(current);
  const { model, corrected } = fractionsOf(p);

  const totalPixels =
    decodedMask?.totalImagePixels ??
    (p.mask && p.mask.width > 0 && p.mask.height > 0 ? p.mask.width * p.mask.height : null);
  const visiblePixels = decodedMask?.visiblePixelCount ?? p.mask?.pixel_count ?? null;
  const exactPhotoFraction: number | null =
    visiblePixels !== null && totalPixels !== null && totalPixels > 0
      ? visiblePixels / totalPixels
      : (p.area_fraction ?? null);
  const extent = decodedMask?.extent ?? asExtent(p.mask?.extent);
  const extentText = describeMaskExtent(extent, t);
  const modelOriginalLabel = p.label;

  useEffect(() => {
    if (selected) {
      cardRef.current?.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
    }
  }, [selected]);

  return (
    <article
      ref={cardRef}
      aria-label={`${mark} ${heading}`}
      data-selected={selected ? "true" : undefined}
      className={`${styles.card} ${styles[`card_${state}`]} ${selected ? styles.cardSelected : ""}`}
    >
      <div className={styles.cardHead}>
        {cls ? (
          <span
            className={styles.swatch}
            style={{ backgroundColor: cls.colour }}
            aria-hidden="true"
          />
        ) : (
          <span className={`${styles.cardMark} ${styles[`marker_${state}`]}`} aria-hidden="true">
            {mark}
          </span>
        )}
        <h4>
          {onSelect && p.type === "region" ? (
            <button
              type="button"
              className={styles.cardTitleButton}
              aria-pressed={selected}
              onClick={onSelect}
            >
              {heading}
            </button>
          ) : (
            heading
          )}
        </h4>
        <StatusBadge status={state} />
        {isContainer ? <Badge tone="muted">{t("review.notMaterialBadge")}</Badge> : null}
        {p.source === "mock" ? <SourceBadge source="mock" /> : null}
      </div>

      {cls?.note ? <p className={styles.small}>{cls.note}</p> : null}
      <p className={styles.stateText}>{stateText(state, t)}.</p>

      {p.type === "region" ? (
        <dl className={styles.meta}>
          {exactPhotoFraction !== null ? (
            <>
              <div>
                <dt>{t("review.visibleAreaRow")}</dt>
                <dd>{t("review.visibleAreaValue", { pct: percent(exactPhotoFraction) })}</dd>
              </div>
              {!isContainer && materialShare !== undefined && materialShare !== null ? (
                <div>
                  <dt>{t("review.materialShareRow")}</dt>
                  <dd>{t("review.materialShareValue", { pct: percent(materialShare) })}</dd>
                </div>
              ) : null}
            </>
          ) : null}
          {visiblePixels !== null && totalPixels !== null ? (
            <div>
              <dt>{t("review.pixelAreaRow")}</dt>
              <dd>
                {t("review.pxCount", {
                  visible: formatNumber(visiblePixels),
                  total: formatNumber(totalPixels),
                })}
              </dd>
            </div>
          ) : null}
          {extentText ? (
            <div>
              <dt>{t("review.classExtentRow")}</dt>
              <dd>{extentText}</dd>
            </div>
          ) : null}
          {p.current_review?.decision === "corrected" &&
          modelOriginalLabel &&
          modelOriginalLabel !== current ? (
            <div>
              <dt>{t("review.aiOriginalLabel")}</dt>
              <dd>{friendlyName(modelOriginalLabel)}</dd>
            </div>
          ) : null}
        </dl>
      ) : p.type === "instance" ? (
        <p className={styles.small}>
          {t("review.objectLabel", { name: friendlyName(modelOriginalLabel) })}
        </p>
      ) : null}

      {p.type === "composition" ? (
        <>
          <Fractions
            items={corrected ?? model}
            basis={typeof p.composition?.["basis"] === "string" ? p.composition["basis"] : ""}
          />
          {corrected ? (
            <>
              <p className={styles.subhead}>{t("review.originalBreakdownSubhead")}</p>
              <Fractions
                items={model}
                basis={typeof p.composition?.["basis"] === "string" ? p.composition["basis"] : ""}
              />
            </>
          ) : null}
        </>
      ) : null}

      {canReview ? <ReviewControls prediction={p} /> : null}
      <History predictionId={p.id} />
    </article>
  );
}
