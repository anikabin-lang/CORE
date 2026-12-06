import { useId } from "react";

import { Badge } from "../../components/Badge";
import { SourceBadge } from "../../components/MockBadge";
import { useI18n } from "../../i18n/I18nProvider";

import { asFractions, currentLabel, percent } from "./geometry";
import type { DecodedMask } from "./maskCache";
import type { Prediction } from "./queries";
import styles from "./review.module.css";
import { classOf, isSegmentationTaxonomy, type MaterialClass } from "./taxonomy";

interface Row {
  code: string;
  cls: MaterialClass | undefined;
  prediction: Prediction | undefined;
  materialShare: number | null;
  photoShare: number | null;
  pixelCount: number | null;
  totalPixels: number | null;
}

function exactRegionStats(
  p: Prediction | undefined,
  decoded: DecodedMask | undefined,
): { photoShare: number | null; pixelCount: number | null; totalPixels: number | null } {
  if (decoded && decoded.totalImagePixels > 0) {
    return {
      photoShare: decoded.visiblePixelCount / decoded.totalImagePixels,
      pixelCount: decoded.visiblePixelCount,
      totalPixels: decoded.totalImagePixels,
    };
  }
  if (p?.mask && p.mask.width > 0 && p.mask.height > 0 && p.mask.pixel_count != null) {
    const total = p.mask.width * p.mask.height;
    return {
      photoShare: p.mask.pixel_count / total,
      pixelCount: p.mask.pixel_count,
      totalPixels: total,
    };
  }
  return {
    photoShare: p?.area_fraction ?? null,
    pixelCount: null,
    totalPixels:
      p?.mask && p.mask.width > 0 && p.mask.height > 0 ? p.mask.width * p.mask.height : null,
  };
}

function summaryRows(
  predictions: Prediction[],
  decodedMasks?: Map<string, DecodedMask>,
): { rows: Row[]; totalMaterial: number | null } {
  const composition = predictions.find((p) => p.type === "composition");
  const fractions = new Map(
    asFractions(composition?.composition?.["components"]).map((c) => [c.label, c.fraction]),
  );
  const byLabel = new Map<string, Prediction>();
  for (const p of predictions) {
    if (p.type !== "region") continue;
    const label = currentLabel(p);
    if (label) byLabel.set(label, p);
  }
  const seen = new Set<string>([...fractions.keys(), ...byLabel.keys()]);
  const rows: Row[] = [...seen].map((code) => {
    const pred = byLabel.get(code);
    const stats = exactRegionStats(pred, pred ? decodedMasks?.get(pred.id) : undefined);
    return {
      code,
      cls: classOf(code),
      prediction: pred,
      materialShare: fractions.get(code) ?? null,
      photoShare: stats.photoShare,
      pixelCount: stats.pixelCount,
      totalPixels: stats.totalPixels,
    };
  });
  rows.sort((a, b) => {
    const aMat = a.cls?.material ?? a.code !== "container";
    const bMat = b.cls?.material ?? b.code !== "container";
    if (aMat !== bMat) return aMat ? -1 : 1;
    return (b.photoShare ?? 0) - (a.photoShare ?? 0);
  });

  const materialRows = rows.filter((r) => r.cls?.material ?? r.code !== "container");
  const hasPhotoShares = materialRows.some((r) => r.photoShare !== null);
  const totalMaterial = hasPhotoShares
    ? materialRows.reduce((s, r) => s + (r.photoShare ?? 0), 0)
    : null;
  return { rows, totalMaterial };
}

function modelLabel(predictions: Prediction[]): string {
  const sample = predictions[0];
  return sample ? `${sample.model.name} ${sample.model.version}` : "";
}

/**
 * Visible-area composition and pixel breakdown for the segmentation model.
 * Keeps material shares strictly distinct from physical weight, volume, or reuse certification.
 */
export function SegmentationSummary({
  predictions,
  opacity,
  onOpacity,
  showOpacityControl = true,
  decodedMasks,
  selectedPredictionId = null,
  onSelectPrediction,
}: {
  predictions: Prediction[];
  opacity: number;
  onOpacity: (value: number) => void;
  showOpacityControl?: boolean;
  decodedMasks?: Map<string, DecodedMask>;
  selectedPredictionId?: string | null;
  onSelectPrediction?: (predictionId: string | null) => void;
}) {
  const { t, formatNumber, localizeStatus } = useI18n();
  const opacityId = useId();
  const sample = predictions[0];
  if (!sample || !isSegmentationTaxonomy(sample.taxonomy.id, sample.taxonomy.version)) {
    return null;
  }

  const { rows, totalMaterial } = summaryRows(predictions, decodedMasks);
  const localizedRows = rows.map((r) => ({ ...r, cls: classOf(r.code, t) }));
  const materialBars = localizedRows.filter(
    (r) => (r.cls?.material ?? r.code !== "container") && (r.materialShare ?? 0) > 0,
  );
  const isMock = sample.source === "mock";

  return (
    <section className={styles.summary} aria-label={t("review.materialSummaryAria")}>
      <div className={styles.runNote}>
        {isMock ? (
          <SourceBadge source="mock" />
        ) : (
          <Badge tone="success">{localizeStatus("live")}</Badge>
        )}
        <span className={styles.mono}>{modelLabel(predictions)}</span>
      </div>

      {showOpacityControl ? (
        <label htmlFor={opacityId} className={styles.opacity}>
          <span>{t("review.overlayOpacityLabel", { pct: Math.round(opacity * 100) })}</span>
          <input
            id={opacityId}
            type="range"
            min={10}
            max={90}
            value={Math.round(opacity * 100)}
            onChange={(e) => onOpacity(Number(e.target.value) / 100)}
          />
        </label>
      ) : null}

      {materialBars.length > 0 ? (
        <div className={styles.compBarWrap} aria-label={t("review.compositionBarAria")}>
          <div className={styles.compBar}>
            {materialBars.map((r) => (
              <span
                key={r.code}
                style={{
                  width: `${Math.max(1, (r.materialShare ?? 0) * 100)}%`,
                  backgroundColor: r.cls?.colour ?? "var(--concrete-500)",
                }}
                title={t("review.tooltipMaterialShare", {
                  name: r.cls?.name ?? r.code,
                  pct: percent(r.materialShare),
                })}
              />
            ))}
          </div>
        </div>
      ) : null}

      <table className={styles.classTable}>
        <caption>{t("review.compositionHeading")}</caption>
        <thead>
          <tr>
            <th scope="col">{t("review.colClass")}</th>
            <th scope="col">{t("review.colShareMaterial")}</th>
            <th scope="col">{t("review.colSharePhoto")}</th>
          </tr>
        </thead>
        <tbody>
          {localizedRows.map((r) => {
            const isNonMaterial = r.cls ? !r.cls.material : r.code === "container";
            const isSelected = Boolean(r.prediction && r.prediction.id === selectedPredictionId);
            const nameText = r.cls?.name ?? r.code.replaceAll("_", " ");
            return (
              <tr key={r.code} className={isSelected ? styles.rowSelected : undefined}>
                <th scope="row">
                  <span
                    className={styles.swatch}
                    style={{ background: r.cls?.colour }}
                    aria-hidden="true"
                  />
                  {r.prediction && onSelectPrediction ? (
                    <button
                      type="button"
                      className={styles.rowTrigger}
                      aria-pressed={isSelected}
                      onClick={() => onSelectPrediction(isSelected ? null : r.prediction!.id)}
                    >
                      {nameText}
                    </button>
                  ) : (
                    nameText
                  )}
                  {isNonMaterial ? t("review.nonMaterialParen") : ""}
                  {r.cls?.note ? <small className={styles.classNote}>{r.cls.note}</small> : null}
                  {r.pixelCount !== null && r.totalPixels !== null ? (
                    <small className={styles.classNote}>
                      {t("review.pxCount", {
                        visible: formatNumber(r.pixelCount),
                        total: formatNumber(r.totalPixels),
                      })}
                    </small>
                  ) : null}
                </th>
                <td>{isNonMaterial ? t("common.noneDash") : percent(r.materialShare)}</td>
                <td>{percent(r.photoShare)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>

      {totalMaterial !== null ? (
        <p className={styles.small}>{t("review.pixelsCovered", { pct: percent(totalMaterial) })}</p>
      ) : null}
    </section>
  );
}
