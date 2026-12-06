import { useState } from "react";

import { Button } from "../../components/Button";
import { SelectField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { useI18n } from "../../i18n/I18nProvider";
import { blank } from "../common/format";
import { ActionError } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { BoxFields } from "./BoxFields";
import { LABEL_PATTERN, boxError, rectanglePolygon, type Box } from "./geometry";
import { useAddDetection, type AddedDetectionBody } from "./queries";
import styles from "./review.module.css";
import { classOf, taxonomyClasses } from "./taxonomy";

/**
 * Record a missed material or object detection as a human-added review entry
 * (never inserted into the ML response). Supports dragging a rectangle on the
 * photograph or adjusting numeric coordinates for keyboard accessibility.
 */
export function AddDetectionForm({
  mediaId,
  defaultType,
  labels,
  taxonomy,
  draft,
  onDraft,
  drawing,
  onDrawing,
}: {
  mediaId: string;
  defaultType: "instance" | "region";
  labels: string[];
  taxonomy: string | null;
  draft: Box | null;
  onDraft: (box: Box | null) => void;
  drawing: boolean;
  onDrawing: (on: boolean) => void;
}) {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const add = useAddDetection(orgId, mediaId);
  const isSegmentation = taxonomy?.startsWith("core-materials-cdwseg") ?? false;
  const [type, setType] = useState(defaultType);
  const [label, setLabel] = useState("");
  const [comment, setComment] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const box = draft ?? { x: 0.25, y: 0.25, w: 0.5, h: 0.5 };
  const listId = `added-labels-${mediaId}`;
  const segClasses = taxonomyClasses(t);

  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const code = label.trim();
    if (!code) {
      return setProblem(isSegmentation ? t("review.chooseMaterialErr") : t("review.enterLabelErr"));
    }
    if (!LABEL_PATTERN.test(code)) {
      return setProblem(t("review.labelRuleErr"));
    }
    const err = boxError(box, t);
    if (err) return setProblem(err);

    const effectiveType = isSegmentation ? "region" : type;
    const body: AddedDetectionBody = {
      type: effectiveType,
      label: code,
      geometry:
        effectiveType === "instance" ? { bbox: box } : { polygons: [rectanglePolygon(box)] },
    };
    const c = blank(comment);
    if (c) body.comment = c;
    setProblem(null);

    const friendly = classOf(code, t)?.name ?? code;
    add.mutate(body, {
      onSuccess: () => {
        setDone(t("review.savedManualDetection", { name: friendly }));
        setLabel("");
        setComment("");
        onDraft(null);
        onDrawing(false);
      },
    });
  };

  if (isSegmentation) {
    return (
      <form
        className={styles.addForm}
        aria-label={t("review.addMissedFormAria")}
        onSubmit={onSubmit}
        noValidate
      >
        <h4>{t("review.addedMissedSummary")}</h4>
        <p className={styles.small}>{t("review.addMissedBody")}</p>

        <div className={styles.buttons}>
          <Button
            variant="secondary"
            aria-pressed={drawing}
            onClick={() => {
              if (!draft) onDraft(box);
              onDrawing(!drawing);
            }}
          >
            {drawing ? t("review.doneDrawingBtn") : t("review.drawRectBtn")}
          </Button>
          {draft ? (
            <Button
              variant="secondary"
              onClick={() => {
                onDraft(null);
                onDrawing(false);
              }}
            >
              {t("review.clearRectBtn")}
            </Button>
          ) : null}
        </div>

        <p className={styles.mono}>
          {draft
            ? t("review.drawnAreaInfo", {
                w: Math.round(box.w * 100),
                h: Math.round(box.h * 100),
              })
            : t("review.noRectDrawnHint")}
        </p>

        <fieldset className={styles.fieldset}>
          <legend>{t("review.selectMaterialLegend")}</legend>
          <div className={styles.taxonomyChoiceGrid}>
            {segClasses.map((cls) => (
              <label
                key={cls.code}
                className={`${styles.taxonomyOption} ${label === cls.code ? styles.taxonomyOptionSelected : ""}`}
              >
                <input
                  type="radio"
                  name={`add-material-${mediaId}`}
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

        <details className={styles.history}>
          <summary>{t("review.adjustCoordsSummary")}</summary>
          <BoxFields legend={t("review.posLegend")} box={box} onChange={onDraft} />
        </details>

        <TextField
          label={t("review.noteOptionalLabel")}
          placeholder={t("review.missedPlaceholder")}
          value={comment}
          maxLength={2000}
          onChange={(e) => setComment(e.target.value)}
        />

        {problem ? (
          <p role="alert" className={styles.error}>
            {problem}
          </p>
        ) : null}
        <ActionError error={add.error} />
        {done && !add.isPending ? (
          <p role="status" className={styles.small}>
            {done}
          </p>
        ) : null}

        <div className={styles.buttons}>
          <Button type="submit" busy={add.isPending}>
            {t("review.saveMissedMaterial")}
          </Button>
        </div>
      </form>
    );
  }

  return (
    <form
      className={styles.addForm}
      aria-label={t("review.addMissedGenericTitle")}
      onSubmit={onSubmit}
      noValidate
    >
      <h4>{t("review.addMissedGenericTitle")}</h4>
      <p className={styles.small}>{t("review.addMissedGenericBody")}</p>
      <div className={styles.buttons}>
        <Button
          variant="secondary"
          aria-pressed={drawing}
          onClick={() => {
            if (!draft) onDraft(box);
            onDrawing(!drawing);
          }}
        >
          {drawing ? t("review.stopDrawingButton") : t("review.drawOnPhotoBtn")}
        </Button>
      </div>
      <SelectField
        label={t("review.kindLabel")}
        value={type}
        onChange={(e) => setType(e.target.value as "instance" | "region")}
      >
        <option value="instance">{t("review.kindInstance")}</option>
        <option value="region">{t("review.kindRegion")}</option>
      </SelectField>
      <TextField
        label={t("review.labelFieldLabel")}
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
      <BoxFields legend={t("review.posLegend")} box={box} onChange={onDraft} />
      <TextField
        label={t("review.commentOptional")}
        value={comment}
        maxLength={2000}
        onChange={(e) => setComment(e.target.value)}
      />
      {problem ? (
        <p role="alert" className={styles.error}>
          {problem}
        </p>
      ) : null}
      <ActionError error={add.error} />
      {done && !add.isPending ? (
        <p role="status" className={styles.small}>
          {done}
        </p>
      ) : null}
      <div className={styles.buttons}>
        <Button type="submit" busy={add.isPending}>
          {t("review.addDetectionSubmit")}
        </Button>
      </div>
    </form>
  );
}
