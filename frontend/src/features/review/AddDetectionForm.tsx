import { useState } from "react";

import { Button } from "../../components/Button";
import { SelectField } from "../../components/Fields";
import { TextField } from "../../components/TextField";
import { blank } from "../common/format";
import { ActionError } from "../common/ui";
import { useOrg } from "../organizations/OrgContext";

import { BoxFields } from "./BoxFields";
import { LABEL_PATTERN, boxError, rectanglePolygon, type Box } from "./geometry";
import { useAddDetection, type AddedDetectionBody } from "./queries";
import styles from "./review.module.css";

/**
 * Record something the model missed. The box comes from drawing on the photograph
 * or from the number fields (the keyboard route); both edit the same draft.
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
  const add = useAddDetection(orgId, mediaId);
  const [type, setType] = useState(defaultType);
  const [label, setLabel] = useState("");
  const [comment, setComment] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const box = draft ?? { x: 0.25, y: 0.25, w: 0.5, h: 0.5 };
  const listId = `added-labels-${mediaId}`;

  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const code = label.trim();
    if (!LABEL_PATTERN.test(code)) {
      return setProblem(
        "Enter the label code: lower-case letters, digits, '_', '.' or '-', starting with a letter.",
      );
    }
    const err = boxError(box);
    if (err) return setProblem(err);
    const body: AddedDetectionBody = {
      type,
      label: code,
      geometry: type === "instance" ? { bbox: box } : { polygons: [rectanglePolygon(box)] },
    };
    const c = blank(comment);
    if (c) body.comment = c;
    setProblem(null);
    add.mutate(body, {
      onSuccess: () => {
        setDone(`Added ${code}.`);
        setLabel("");
        setComment("");
        onDraft(null);
        onDrawing(false);
      },
    });
  };

  return (
    <form
      className={styles.addForm}
      aria-label="Add a missed detection"
      onSubmit={onSubmit}
      noValidate
    >
      <h4>Add a missed detection</h4>
      <p className={styles.small}>
        Draw a rectangle on the photograph, or type its position below. A region is saved as that
        rectangle. Added detections are recorded as a reviewer&apos;s work, not the model&apos;s,
        and cannot be withdrawn here once saved.
      </p>
      <div className={styles.buttons}>
        <Button
          variant="secondary"
          aria-pressed={drawing}
          onClick={() => {
            if (!draft) onDraft(box);
            onDrawing(!drawing);
          }}
        >
          {drawing ? "Stop drawing" : "Draw on photograph"}
        </Button>
      </div>
      <SelectField
        label="Kind"
        value={type}
        onChange={(e) => setType(e.target.value as "instance" | "region")}
      >
        <option value="instance">Object (box)</option>
        <option value="region">Material region (rectangle)</option>
      </SelectField>
      <TextField
        label="Label"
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
        The API does not publish the label list yet; the server checks the label
        {taxonomy ? ` against ${taxonomy}` : " against this inspection's taxonomy"}.
      </p>
      <BoxFields legend="Position (0–1 of the image)" box={box} onChange={onDraft} />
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
      <ActionError error={add.error} />
      {done && !add.isPending ? (
        <p role="status" className={styles.small}>
          {done}
        </p>
      ) : null}
      <div className={styles.buttons}>
        <Button type="submit" busy={add.isPending}>
          Add detection
        </Button>
      </div>
    </form>
  );
}
