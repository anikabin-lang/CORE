import { Badge } from "../../components/Badge";
import { dateTime } from "../common/format";

import { asFractions, currentLabel, percent } from "./geometry";
import type { Prediction } from "./queries";
import styles from "./review.module.css";
import { classOf, LIMITATIONS, type MaterialClass } from "./taxonomy";

interface Row {
  cls: MaterialClass;
  /** Share of the whole photograph. */
  area: number;
}

/**
 * The real model's result for one photograph: the colour key, the estimated visible-area
 * percentages, the model and time of the analysis, and what the model cannot do.
 * Nothing here is a weight, a volume or a confidence. Shows nothing for other models.
 */
export function SegmentationSummary({
  predictions,
  opacity,
  onOpacity,
}: {
  predictions: Prediction[];
  opacity: number;
  onOpacity: (value: number) => void;
}) {
  const rows: Row[] = predictions.flatMap((p) => {
    // The model's own labels: corrections are shown on the cards, not folded into these figures.
    const cls = p.type === "region" ? classOf(p, p.label) : null;
    return cls ? [{ cls, area: p.area_fraction ?? 0 }] : [];
  });
  const first = predictions.find((p) => p.type === "region" && classOf(p, p.label));
  if (!first) return null;

  const composition = predictions.find((p) => p.type === "composition");
  const shares = new Map(
    asFractions(composition?.composition?.["components"]).map((c) => [c.label, c.fraction]),
  );
  rows.sort((a, b) => b.area - a.area);
  const materials = rows.filter((r) => r.cls.material);
  const others = rows.filter((r) => !r.cls.material);
  const materialArea = materials.reduce((sum, r) => sum + r.area, 0);
  const corrected = predictions.some((p) => currentLabel(p) !== p.label);

  return (
    <section className={styles.summary} aria-labelledby="segmentation-heading">
      <h4 id="segmentation-heading" className={styles.subhead}>
        Material segmentation <Badge tone="warning">Research baseline</Badge>
      </h4>
      <label className={styles.opacity}>
        Overlay opacity
        <input
          type="range"
          min={0}
          max={100}
          step={5}
          value={Math.round(opacity * 100)}
          onChange={(e) => onOpacity(Number(e.target.value) / 100)}
        />
        <span className={styles.mono}>{Math.round(opacity * 100)}%</span>
      </label>

      <table className={styles.classTable}>
        <caption>Estimated visible-area percentage</caption>
        <thead>
          <tr>
            <th scope="col">Material</th>
            <th scope="col">Of material seen</th>
            <th scope="col">Of photograph</th>
          </tr>
        </thead>
        <tbody>
          {[...materials, ...others].map(({ cls, area }) => (
            <tr key={cls.code}>
              <th scope="row">
                <span
                  className={styles.swatch}
                  style={{ background: cls.colour }}
                  aria-hidden="true"
                />
                {cls.name}
                {cls.material ? "" : " (not a material)"}
                {cls.note ? <span className={styles.classNote}>{cls.note}</span> : null}
              </th>
              <td className={styles.mono}>
                {cls.material && shares.has(cls.code) ? percent(shares.get(cls.code)!) : "—"}
              </td>
              <td className={styles.mono}>{percent(area)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className={styles.small}>
        Pixels classed as a material: {percent(Math.min(materialArea, 1))} of the photograph. These
        are areas visible in this picture, not weight, volume or quantity.
        {corrected ? " Reviewer corrections are listed on the cards below, not counted here." : ""}
      </p>
      <p className={styles.small}>
        Model{" "}
        <span className={styles.mono}>
          {first.model.name} {first.model.version}
        </span>
        , analysed {dateTime(first.created_at)}.
      </p>
      <div className={styles.limits} role="note" aria-label="Model limitations">
        <strong>Check every result. The model has limits:</strong>
        <ul>
          {LIMITATIONS.map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
      </div>
    </section>
  );
}
