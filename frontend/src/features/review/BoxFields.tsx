import { TextField } from "../../components/TextField";
import { useI18n } from "../../i18n/I18nProvider";

import type { Box } from "./geometry";
import styles from "./review.module.css";

const FIELD_KEYS: {
  key: keyof Box;
  labelKey: "review.boxLeft" | "review.boxTop" | "review.boxWidth" | "review.boxHeight";
}[] = [
  { key: "x", labelKey: "review.boxLeft" },
  { key: "y", labelKey: "review.boxTop" },
  { key: "w", labelKey: "review.boxWidth" },
  { key: "h", labelKey: "review.boxHeight" },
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
  const { t } = useI18n();
  return (
    <fieldset className={styles.fieldset}>
      <legend>{legend}</legend>
      <div className={styles.boxGrid}>
        {FIELD_KEYS.map((f) => (
          <TextField
            key={f.key}
            label={t(f.labelKey)}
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
