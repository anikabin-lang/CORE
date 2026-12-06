import { useEffect, useRef, useState } from "react";

import type { ModelRun } from "../../api/types";

import { asFractions, currentLabel } from "./geometry";
import type { DecodedMask } from "./maskCache";
import type { Prediction } from "./queries";

/** True when a key press comes from a form field, where the viewer's shortcuts must stay out. */
export function inField(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target instanceof HTMLInputElement && target.type === "range") return true;
  return Boolean(target.closest("input, textarea, select, [contenteditable]"));
}

/** A pointer position as fractions (0 to 1) of an element's box. */
export function pointInElement(
  el: HTMLElement,
  clientX: number,
  clientY: number,
): [number, number] {
  const rect = el.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return [0, 0];
  return [
    Math.min(1, Math.max(0, (clientX - rect.left) / rect.width)),
    Math.min(1, Math.max(0, (clientY - rect.top) / rect.height)),
  ];
}

/** Share of the image a prediction covers, from the best data available, as a percentage. */
export function exactPct(p: Prediction, decoded: DecodedMask | undefined): number | null {
  if (decoded && decoded.totalImagePixels > 0) {
    return (decoded.visiblePixelCount / decoded.totalImagePixels) * 100;
  }
  if (p.mask && p.mask.width > 0 && p.mask.height > 0 && p.mask.pixel_count != null) {
    return (p.mask.pixel_count / (p.mask.width * p.mask.height)) * 100;
  }
  if (p.area_fraction !== null && p.area_fraction !== undefined) {
    return p.area_fraction * 100;
  }
  return null;
}

/** Detected materials first, then the container, then the composition and other kinds. */
function orderType(p: Prediction): number {
  if (p.type === "region") return currentLabel(p) === "container" ? 1 : 0;
  return p.type === "instance" ? 0 : 2;
}

/** Cards in reading order: by kind, then by the share of the image, largest first. */
export function orderPredictions(
  predictions: Prediction[],
  decodedMasks: Map<string, DecodedMask>,
): Prediction[] {
  return [...predictions].sort((a, b) => {
    const diff = orderType(a) - orderType(b);
    if (diff !== 0) return diff;
    const pctA = exactPct(a, decodedMasks.get(a.id)) ?? 0;
    const pctB = exactPct(b, decodedMasks.get(b.id)) ?? 0;
    return pctB - pctA;
  });
}

/** Material label to its share of visible material, from the composition prediction. */
export function materialSharesOf(predictions: Prediction[]): Map<string, number> {
  const shares = new Map<string, number>();
  const composition = predictions.find((p) => p.type === "composition");
  for (const item of asFractions(composition?.composition?.["components"])) {
    shares.set(item.label, item.fraction);
  }
  return shares;
}

/** Clicking again on the same spot cycles through the overlapping predictions under it. */
export function nextHit(hits: Prediction[], selectedId: string | null): Prediction {
  const current = hits.findIndex((h) => h.id === selectedId);
  return current >= 0 && hits.length > 1 ? hits[(current + 1) % hits.length]! : hits[0]!;
}

/** Where a click landed on the image, as fractions, or null when it missed or the image has no size. */
export function clickOnImage(img: HTMLElement, clientX: number, clientY: number) {
  const rect = img.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return null;
  const u = (clientX - rect.left) / rect.width;
  const v = (clientY - rect.top) / rect.height;
  return u < 0 || u > 1 || v < 0 || v > 1 ? null : ([u, v] as const);
}

/**
 * What the overlay needs: whether a click can hit something (class masks or outlines), and whether
 * to show the state key (outlines or reviewer additions, but no labelled regions).
 */
export function describePredictions(
  predictions: Prediction[],
  addedCount: number,
  highlights: boolean,
) {
  const hasMasks = predictions.some((p) => p.mask !== null);
  const hasShapes = predictions.some(
    (p) => p.bbox !== null || p.polygons !== null || p.current_review?.corrected_payload != null,
  );
  const hasRegions = predictions.some((p) => p.type === "region");
  return {
    interactive: highlights && (hasMasks || hasShapes),
    showKey: highlights && (hasShapes || addedCount > 0) && !hasRegions,
  };
}

/** Which kind of manual detection the form should offer first, given what the run produced. */
export function defaultAddType(run: ModelRun | null): "region" | "instance" {
  return run?.tasks.includes("instance") && !run.tasks.includes("region") ? "instance" : "region";
}

/** The photograph's own title, falling back to a generic one. */
export function pickTitle(
  videoName: string | null | undefined,
  mediaName: string | null | undefined,
  fallback: string,
): string {
  return videoName ?? mediaName ?? fallback;
}

/**
 * State that belongs to one photograph: it reads as `empty` when another photograph is open,
 * so a selection or a drawing never carries over from one photograph to the next.
 */
export function useScopedState<T>(mediaId: string | undefined, empty: T) {
  const [state, setState] = useState<{ mediaId: string; value: T } | null>(null);
  const value = mediaId !== undefined && state?.mediaId === mediaId ? state.value : empty;
  const set = (next: T | ((cur: T) => T)) => {
    if (mediaId === undefined) return;
    setState((cur) => {
      const currentValue = cur?.mediaId === mediaId ? cur.value : empty;
      const resolved = typeof next === "function" ? (next as (c: T) => T)(currentValue) : next;
      return { mediaId, value: resolved };
    });
  };
  return [value, set] as const;
}

/** Escape closes the viewer; the arrow keys step through the photographs. */
export function useViewerKeys(
  index: number,
  photoIds: string[],
  onSelectPhoto: (mediaId: string) => void,
  onClose: () => void,
) {
  const latest = useRef({ index, photoIds, onSelectPhoto, onClose });
  useEffect(() => {
    latest.current = { index, photoIds, onSelectPhoto, onClose };
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const { index: i, photoIds: ids, onSelectPhoto: select, onClose: close } = latest.current;
      if (e.key === "Escape") return close();
      if (inField(e.target)) return;
      if (e.key === "ArrowLeft" && i > 0) select(ids[i - 1]!);
      else if (e.key === "ArrowRight" && i < ids.length - 1) select(ids[i + 1]!);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}
