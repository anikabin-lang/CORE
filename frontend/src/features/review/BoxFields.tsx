import { TextField } from "../../components/TextField";

import type { Box } from "./geometry";
import styles from "./review.module.css";

const FIELDS: { key: keyof Box; label: string }[] = [
  { key: "x", label: "Left (x)" },
  { key: "y", label: "Top (y)" },
  { key: "w", label: "Width (w)" },
  { key: "h", label: "Height (h)" },
];

/** A box typed as numbers: the keyboard alternative to drawing on the photograph. */
export function BoxFields({
  legend,
  box,
  onChange,
}: {
  legend: string;
  box: Box;
  onChange: (box: Box) => void;
}) {
  return (
    <fieldset className={styles.fieldset}>
      <legend>{legend}</legend>
      <div className={styles.boxGrid}>
        {FIELDS.map((f) => (
          <TextField
            key={f.key}
            label={f.label}
            type="number"
            inputMode="decimal"
            min={0}
            max={1}
            step={0.01}
            value={Number.isFinite(box[f.key]) ? box[f.key] : ""}
            onChange={(e) => onChange({ ...box, [f.key]: e.target.valueAsNumber })}
          />
        ))}
      </div>
    </fieldset>
  );
}
