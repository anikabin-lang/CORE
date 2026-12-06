import type { CSSProperties } from "react";

import { useI18n } from "../../i18n/I18nProvider";
import { useOrg } from "../organizations/OrgContext";

import {
  addedShape,
  currentLabel,
  humanLabel,
  shapesOf,
  shortStatusLabel,
  stateOf,
  type Box,
  type ExtentBox,
  type OverlayState,
  type Polygon,
} from "./geometry";
import { maskSourceUrl, type DecodedMask } from "./maskCache";
import type { Prediction, Review } from "./queries";
import styles from "./review.module.css";
import { classOf, type MaterialClass } from "./taxonomy";

export interface Marked {
  mark: string;
  item: Prediction;
}

const ALL_STATES: OverlayState[] = [
  "unreviewed",
  "accepted",
  "corrected",
  "uncertain",
  "rejected",
  "added",
];

function anchor(box: Box | null, polygons: Polygon[] | null): [number, number] | null {
  if (box) return [box.x, box.y];
  const pt = polygons?.[0]?.[0];
  return pt ?? null;
}

function Shape({
  box,
  polygons,
  variant,
  faint,
  label,
}: {
  box: Box | null;
  polygons: Polygon[] | null;
  variant: OverlayState;
  faint?: boolean;
  label: string;
}) {
  if (!box && !polygons) return null;
  const className = `${styles.shape} ${styles[`shape_${variant}`]} ${faint ? styles.faint : ""}`;
  return (
    <g
      className={className}
      data-state={variant}
      data-variant={faint ? "original" : "current"}
      aria-label={faint ? undefined : label}
      aria-hidden={faint || undefined}
    >
      {polygons?.map((pts, i) => {
        const points = pts.map(([x, y]) => `${x * 100},${y * 100}`).join(" ");
        return (
          <g key={i}>
            <polygon points={points} className={styles.halo} />
            <polygon points={points} className={styles.stroke} />
          </g>
        );
      })}
      {!polygons && box ? (
        <g>
          <rect
            x={box.x * 100}
            y={box.y * 100}
            width={box.w * 100}
            height={box.h * 100}
            className={styles.halo}
          />
          <rect
            x={box.x * 100}
            y={box.y * 100}
            width={box.w * 100}
            height={box.h * 100}
            className={styles.stroke}
          />
        </g>
      ) : null}
    </g>
  );
}

function Marker({
  at,
  text,
  variant,
  label,
}: {
  at: [number, number];
  text: string;
  variant: OverlayState;
  label: string;
}) {
  return (
    <span
      className={`${styles.marker} ${styles[`marker_${variant}`]}`}
      style={{ left: `${at[0] * 100}%`, top: `${at[1] * 100}%` }}
      aria-label={label}
    >
      {text}
    </span>
  );
}

function effectiveMaskOpacity(
  baseOpacity: number | undefined,
  state: OverlayState,
  isSelected: boolean,
  hasSelection: boolean,
): number | undefined {
  if (!hasSelection && baseOpacity === undefined) {
    return state === "rejected" ? 0.2 : undefined;
  }
  const base = baseOpacity ?? 0.45;
  if (hasSelection) {
    if (isSelected) return Math.min(0.88, Math.max(base + 0.25, 0.65));
    return state === "rejected" ? 0.06 : Math.max(0.08, base * 0.22);
  }
  return state === "rejected" ? Math.min(0.18, base * 0.4) : base;
}

function maskStyle(url: string, cls: MaterialClass | undefined, opacity?: number): CSSProperties {
  return {
    maskImage: `url("${url}")`,
    WebkitMaskImage: `url("${url}")`,
    ...(cls ? { background: cls.colour } : {}),
    ...(opacity !== undefined ? { opacity } : {}),
  };
}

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

/** Draw every prediction and added detection over the photograph in normalised coordinates. */
export function Overlay({
  predictions,
  added,
  draft,
  maskOpacity,
  selectedPredictionId = null,
  decodedMasks,
  showHighlights = true,
}: {
  predictions: Marked[];
  added: Review[];
  draft: Box | null;
  maskOpacity?: number;
  selectedPredictionId?: string | null;
  decodedMasks?: Map<string, DecodedMask>;
  showHighlights?: boolean;
}) {
  const { orgId } = useOrg();
  const { t } = useI18n();
  const hasSelection = selectedPredictionId !== null;
  const shapes = predictions.map((m) => ({
    ...m,
    state: stateOf(m.item),
    ...shapesOf(m.item),
    label: currentLabel(m.item),
  }));
  const selectedPrediction = hasSelection
    ? (predictions.find((m) => m.item.id === selectedPredictionId)?.item ?? null)
    : null;
  const selectedExtent: ExtentBox | null = selectedPrediction
    ? (decodedMasks?.get(selectedPrediction.id)?.extent ??
      asExtent(selectedPrediction.mask?.extent))
    : null;
  const showSelectedExtent =
    showHighlights &&
    selectedExtent !== null &&
    selectedExtent.w > 0 &&
    selectedExtent.h > 0 &&
    selectedExtent.w * selectedExtent.h < 0.88 &&
    !selectedPrediction?.polygons &&
    !selectedPrediction?.bbox;

  const addedShapes = added
    .map((r, i) => ({
      review: r,
      mark: `+${i + 1}`,
      ...addedShape(r),
    }))
    .filter((a) => a.box || a.polygons);

  return (
    <div className={styles.overlay}>
      {showHighlights
        ? shapes.map(({ item, state, label }) => {
            const decoded = decodedMasks?.get(item.id);
            const url = decoded?.objectUrl ?? (item.mask ? maskSourceUrl(orgId, item) : null);
            if (!url) return null;
            const isSelected = item.id === selectedPredictionId;
            const opacity = effectiveMaskOpacity(maskOpacity, state, isSelected, hasSelection);
            const cls = classOf(label, t);
            return (
              <div
                key={`mask-${item.id}`}
                data-label={label ?? undefined}
                data-prediction-id={item.id}
                data-selected={isSelected ? "true" : undefined}
                data-dimmed={hasSelection && !isSelected ? "true" : undefined}
                className={`${styles.mask} ${styles[`mask_${state}`]} ${isSelected ? styles.maskSelected : ""}`}
                style={maskStyle(url, cls, opacity)}
                aria-hidden="true"
              />
            );
          })
        : null}

      <svg viewBox="0 0 100 100" preserveAspectRatio="none" className={styles.svg}>
        {showHighlights
          ? shapes.map(({ item, state, box, polygons, correctedBox, correctedPolygons, label }) => {
              const name = classOf(label, t)?.name ?? humanLabel(label);
              const changed = Boolean(correctedBox || correctedPolygons);
              return (
                <g key={item.id}>
                  <Shape
                    box={box}
                    polygons={polygons}
                    variant={state}
                    faint={changed}
                    label={t("review.shapeStateSr", {
                      name,
                      state: shortStatusLabel(state, t),
                    })}
                  />
                  {changed ? (
                    <Shape
                      box={correctedBox}
                      polygons={correctedPolygons}
                      variant="corrected"
                      label={t("review.shapeCorrectedSr", { name })}
                    />
                  ) : null}
                </g>
              );
            })
          : null}

        {showSelectedExtent && selectedExtent ? (
          <rect
            x={selectedExtent.x * 100}
            y={selectedExtent.y * 100}
            width={selectedExtent.w * 100}
            height={selectedExtent.h * 100}
            className={styles.extentOutline}
            aria-label={t("review.selectedExtentAria")}
          />
        ) : null}

        {showHighlights
          ? addedShapes.map(({ review, box, polygons }) => {
              const name =
                classOf(review.corrected_label, t)?.name ?? humanLabel(review.corrected_label);
              return (
                <Shape
                  key={review.id}
                  box={box}
                  polygons={polygons}
                  variant="added"
                  label={t("review.shapeAddedSr", { name })}
                />
              );
            })
          : null}
        {draft ? (
          <rect
            x={draft.x * 100}
            y={draft.y * 100}
            width={draft.w * 100}
            height={draft.h * 100}
            className={styles.draft}
          />
        ) : null}
      </svg>

      {showHighlights
        ? shapes.map(
            ({ item, mark, state, box, polygons, correctedBox, correctedPolygons, label }) => {
              const at = anchor(correctedBox ?? box, correctedPolygons ?? polygons);
              const name = classOf(label, t)?.name ?? humanLabel(label);
              return at ? (
                <Marker
                  key={`m-${item.id}`}
                  at={at}
                  text={mark}
                  variant={state}
                  label={t("review.detectionMarkerAria", { mark, name })}
                />
              ) : null;
            },
          )
        : null}
      {showHighlights
        ? addedShapes.map(({ review, mark, box, polygons }) => {
            const at = anchor(box, polygons);
            const name =
              classOf(review.corrected_label, t)?.name ?? humanLabel(review.corrected_label);
            return at ? (
              <Marker
                key={`m-${review.id}`}
                at={at}
                text={mark}
                variant="added"
                label={t("review.addedMarkerAria", { mark, name })}
              />
            ) : null;
          })
        : null}
    </div>
  );
}

/** Static state-line legend for box/polygon detections without class masks. */
export function OverlayLegend() {
  const { t } = useI18n();
  return (
    <ul className={styles.legend} aria-label={t("review.overlayKeyAria")}>
      {ALL_STATES.map((state) => (
        <li key={state}>
          <svg width="32" height="14" viewBox="0 0 32 14" aria-hidden="true">
            <g className={`${styles.shape} ${styles[`shape_${state}`]}`}>
              <rect x="2" y="2" width="28" height="10" className={styles.stroke} />
            </g>
          </svg>
          <span className={styles[`marker_${state}`]} />
          <span>
            {state === "unreviewed" ? t("review.notReviewedDashed") : shortStatusLabel(state, t)}
          </span>
        </li>
      ))}
    </ul>
  );
}

function areaPercentFor(p: Prediction, decoded: DecodedMask | undefined): number | null {
  if (decoded && decoded.totalImagePixels > 0) {
    return (decoded.visiblePixelCount / decoded.totalImagePixels) * 100;
  }
  if (p.mask && p.mask.pixel_count != null && p.mask.width > 0 && p.mask.height > 0) {
    return (p.mask.pixel_count / (p.mask.width * p.mask.height)) * 100;
  }
  if (p.area_fraction !== null && p.area_fraction !== undefined) {
    return p.area_fraction * 100;
  }
  return null;
}

/**
 * Interactive material legend placed directly with the photograph. Clicking any
 * category isolates/highlights its segmentation mask and focuses its detail card.
 */
export function MaterialLegend({
  predictions,
  decodedMasks,
  selectedPredictionId,
  onSelect,
}: {
  predictions: Prediction[];
  decodedMasks: Map<string, DecodedMask>;
  selectedPredictionId: string | null;
  onSelect: (predictionId: string | null) => void;
}) {
  const { t } = useI18n();
  const regions = predictions.filter((p) => p.type === "region");
  if (regions.length === 0) return null;

  const sorted = [...regions].sort((a, b) => {
    const aCont = currentLabel(a) === "container" ? 1 : 0;
    const bCont = currentLabel(b) === "container" ? 1 : 0;
    if (aCont !== bCont) return aCont - bCont;
    const aPct = areaPercentFor(a, decodedMasks.get(a.id)) ?? 0;
    const bPct = areaPercentFor(b, decodedMasks.get(b.id)) ?? 0;
    return bPct - aPct;
  });

  const materials = sorted.filter((p) => {
    const label = currentLabel(p);
    const cls = classOf(label, t);
    return cls ? cls.material : label !== "container";
  });
  const nonMaterials = sorted.filter((p) => {
    const label = currentLabel(p);
    const cls = classOf(label, t);
    return cls ? !cls.material : label === "container";
  });

  const renderChip = (p: Prediction, isContainer: boolean) => {
    const label = currentLabel(p);
    const cls = classOf(label, t);
    const isSelected = p.id === selectedPredictionId;
    const pct = areaPercentFor(p, decodedMasks.get(p.id));
    const statusLabel = shortStatusLabel(stateOf(p), t);
    return (
      <button
        key={p.id}
        type="button"
        aria-pressed={isSelected}
        className={`${styles.legendButton} ${isSelected ? styles.legendButtonSelected : ""}`}
        onClick={() => onSelect(isSelected ? null : p.id)}
      >
        <span
          className={styles.swatch}
          style={{ backgroundColor: cls?.colour ?? "var(--concrete-500)" }}
          aria-hidden="true"
        />
        <span className={styles.legendText}>
          <strong>{cls?.name ?? humanLabel(label)}</strong>
          {isContainer ? (
            <span className={styles.legendSubtag}>{t("review.nonMaterialContainer")}</span>
          ) : null}
        </span>
        {pct !== null ? <span className={styles.legendPct}>{pct.toFixed(1)}%</span> : null}
        <span className={styles.legendStatus}>{statusLabel}</span>
      </button>
    );
  };

  return (
    <div className={styles.materialLegendWrap} aria-label={t("review.materialLegendAria")}>
      <div className={styles.legendHeader}>
        <span className={styles.mono}>{t("review.materialLegendHint")}</span>
        {selectedPredictionId ? (
          <button type="button" className={styles.clearLink} onClick={() => onSelect(null)}>
            {t("review.showAllChips")}
          </button>
        ) : null}
      </div>
      {materials.length > 0 ? (
        <div
          className={styles.legendGrid}
          role="group"
          aria-label={t("review.detectedMaterialsAria")}
        >
          {materials.map((p) => renderChip(p, false))}
        </div>
      ) : null}
      {nonMaterials.length > 0 ? (
        <div
          className={styles.legendNonMaterial}
          role="group"
          aria-label={t("review.nonMaterialClassesAria")}
        >
          {nonMaterials.map((p) => renderChip(p, true))}
        </div>
      ) : null}
    </div>
  );
}
