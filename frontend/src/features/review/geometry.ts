import { tStandalone } from "../../i18n/I18nProvider";
import type { Prediction, Review } from "./queries";

/**
 * Pure helpers for drawing predictions and reviews. Coordinates are normalised 0–1 in
 * the upright rendition the model saw (origin top-left), the same frame as the preview.
 */

export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}
export type Polygon = [number, number][];

export interface ExtentBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** What a person should understand about one shape: who produced it and who checked it. */
export type OverlayState =
  "unreviewed" | "accepted" | "corrected" | "uncertain" | "rejected" | "added";

export function stateText(state: OverlayState, t: typeof tStandalone = tStandalone): string {
  switch (state) {
    case "accepted":
      return t("review.aiPredictionConfirmed").replace(/\.$/, "");
    case "corrected":
      return t("review.aiPredictionCorrected").replace(/\.$/, "");
    case "uncertain":
      return t("review.aiPredictionUncertain").replace(/\.$/, "");
    case "rejected":
      return t("review.aiPredictionRejected").replace(/\.$/, "");
    case "added":
      return t("review.addedByReviewerState");
    default:
      return t("review.aiPredictionUnreviewed").replace(/\.$/, "");
  }
}

export function shortStatusLabel(state: OverlayState, t: typeof tStandalone = tStandalone): string {
  switch (state) {
    case "accepted":
      return t("review.confirmedShort");
    case "corrected":
      return t("review.correctedShort");
    case "uncertain":
      return t("review.uncertainShort");
    case "rejected":
      return t("review.rejectedShort");
    case "added":
      return t("review.addedShort");
    default:
      return t("review.needsReview");
  }
}

/** The server's label rule (``reviews/schemas.py``), checked before sending. */
export const LABEL_PATTERN = /^[a-z][a-z0-9_.-]{0,99}$/;

export const humanLabel = (code: string | null | undefined) =>
  code ? code.replaceAll("_", " ") : "—";

/** Plain-language spatial description of a class mask's normalised extent (never an object box). */
export function describeMaskExtent(
  extent: ExtentBox | null | undefined,
  t: typeof tStandalone = tStandalone,
): string | null {
  if (!extent || extent.w <= 0 || extent.h <= 0) return null;
  const cx = extent.x + extent.w / 2;
  const cy = extent.y + extent.h / 2;
  const vKey = cy < 0.36 ? "top" : cy > 0.64 ? "bottom" : "middle";
  const hKey = cx < 0.36 ? "left" : cx > 0.64 ? "right" : "centre";
  const spanW = Math.round(extent.w * 100);
  const spanH = Math.round(extent.h * 100);
  if (spanW >= 65 && spanH >= 65) {
    return t("review.extentBroad", { w: spanW, h: spanH });
  }
  const vertical = t(`review.positions.${vKey}`);
  const horizontal = t(`review.positions.${hKey}`);
  return t("review.extentCoverage", { vertical, horizontal, w: spanW, h: spanH });
}

const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

export function asBox(value: unknown): Box | null {
  if (!value || typeof value !== "object") return null;
  const { x, y, w, h } = value as Record<string, unknown>;
  return isNum(x) && isNum(y) && isNum(w) && isNum(h) ? { x, y, w, h } : null;
}

export function asPolygons(value: unknown): Polygon[] | null {
  if (!Array.isArray(value)) return null;
  const polygons = value.filter(
    (p): p is Polygon =>
      Array.isArray(p) &&
      p.length >= 3 &&
      p.every((pt) => Array.isArray(pt) && pt.length >= 2 && isNum(pt[0]) && isNum(pt[1])),
  );
  return polygons.length > 0 ? polygons : null;
}

export interface Fraction {
  label: string;
  fraction: number;
}

export function asFractions(value: unknown): Fraction[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((c) => {
    if (!c || typeof c !== "object") return [];
    const { label, fraction } = c as Record<string, unknown>;
    return typeof label === "string" && isNum(fraction) ? [{ label, fraction }] : [];
  });
}

export function stateOf(p: Pick<Prediction, "review_status">): OverlayState {
  return p.review_status;
}

/** The label a person should read now: a reviewer's correction wins over the model. */
export function currentLabel(p: Prediction): string | null {
  return p.current_review?.decision === "corrected" && p.current_review.corrected_label
    ? p.current_review.corrected_label
    : p.label;
}

/** The predicted shape, and the reviewer's corrected shape when there is one. */
export function shapesOf(p: Prediction) {
  const corrected =
    p.current_review?.decision === "corrected" ? p.current_review.corrected_payload : null;
  return {
    box: asBox(p.bbox),
    polygons: asPolygons(p.polygons),
    correctedBox: asBox(corrected?.["bbox"]),
    correctedPolygons: asPolygons(corrected?.["polygons"]),
  };
}

/** The class fractions of a composition: the reviewer's if corrected, else the model's. */
export function fractionsOf(p: Prediction): { model: Fraction[]; corrected: Fraction[] | null } {
  const corrected =
    p.current_review?.decision === "corrected"
      ? asFractions(p.current_review.corrected_payload?.["components"])
      : [];
  return {
    model: asFractions(p.composition?.["components"]),
    corrected: corrected.length > 0 ? corrected : null,
  };
}

/** Added detections of a photograph (reviews with no prediction). */
export const addedOf = (reviews: Review[]) => reviews.filter((r) => r.decision === "added");

export function addedShape(r: Review) {
  return {
    box: asBox(r.corrected_payload?.["bbox"]),
    polygons: asPolygons(r.corrected_payload?.["polygons"]),
  };
}

/** Keep a box inside the image and give it a small minimum area. */
export function clampBox(b: Box): Box {
  const r = (n: number) => Math.round(n * 10000) / 10000;
  const x = Math.min(Math.max(b.x, 0), 0.999);
  const y = Math.min(Math.max(b.y, 0), 0.999);
  const w = Math.min(Math.max(b.w, 0.001), 1 - x);
  const h = Math.min(Math.max(b.h, 0.001), 1 - y);
  return { x: r(x), y: r(y), w: r(w), h: r(h) };
}

/** A box is valid for the API when it has an area and lies inside the image. */
export function boxError(b: Box, t: typeof tStandalone = tStandalone): string | null {
  const vals = [b.x, b.y, b.w, b.h];
  if (vals.some((v) => !Number.isFinite(v) || v < 0 || v > 1)) {
    return t("review.boxValueRangeErr");
  }
  if (b.w <= 0 || b.h <= 0) return t("review.boxSizePosErr");
  if (b.x + b.w > 1.000001 || b.y + b.h > 1.000001) return t("review.boxInsideImgErr");
  return null;
}

export const rectanglePolygon = (b: Box): Polygon => [
  [b.x, b.y],
  [b.x + b.w, b.y],
  [b.x + b.w, b.y + b.h],
  [b.x, b.y + b.h],
];

export const percent = (n: number | null | undefined) =>
  n === null || n === undefined ? "—" : `${Math.round(n * 1000) / 10}%`;
