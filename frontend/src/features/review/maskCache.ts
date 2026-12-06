import { useEffect, useState } from "react";

import { asBox, asPolygons, currentLabel, type ExtentBox, type Polygon } from "./geometry";
import type { Prediction } from "./queries";

export interface DecodedMask {
  width: number;
  height: number;
  /** 0 or 255 foreground flag per pixel (row-major). Kept single-channel for low memory footprint. */
  alpha: Uint8Array;
  visiblePixelCount: number;
  totalImagePixels: number;
  extent: ExtentBox | null;
  /** Reused blob URL so CSS mask-image avoids re-fetching/re-downloading the same mask PNG. */
  objectUrl?: string | null;
}

const MAX_CACHE_ENTRIES = 48;
const resolvedCache = new Map<string, DecodedMask | null>();
const inflightCache = new Map<string, Promise<DecodedMask | null>>();

function revokeMaskUrl(entry: DecodedMask | null | undefined) {
  if (entry?.objectUrl && typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") {
    try {
      URL.revokeObjectURL(entry.objectUrl);
    } catch {
      /* ignore */
    }
  }
}

function remember(key: string, value: DecodedMask | null) {
  if (resolvedCache.has(key)) {
    const prev = resolvedCache.get(key);
    if (prev !== value) revokeMaskUrl(prev);
    resolvedCache.delete(key);
  }
  resolvedCache.set(key, value);
  while (resolvedCache.size > MAX_CACHE_ENTRIES) {
    const oldest = resolvedCache.keys().next().value;
    if (oldest === undefined) break;
    revokeMaskUrl(resolvedCache.get(oldest));
    resolvedCache.delete(oldest);
  }
}

export function maskSourceUrl(orgId: string, prediction: Prediction): string | null {
  const mask = prediction.mask;
  if (!mask) return null;
  if (
    mask.url &&
    (mask.url.startsWith("data:") || mask.url.startsWith("blob:") || mask.url.includes(".test/"))
  ) {
    return mask.url;
  }
  if (orgId) {
    return `/api/v1/orgs/${encodeURIComponent(orgId)}/predictions/${encodeURIComponent(prediction.id)}/mask`;
  }
  return mask.url ?? null;
}

/** Build a compact DecodedMask from raw RGBA canvas pixels (L PNG decodes as R=G=B=v, A=255). */
export function buildDecodedMask(
  width: number,
  height: number,
  rgba: Uint8ClampedArray,
): DecodedMask {
  const total = width * height;
  const alpha = new Uint8Array(total);
  let visiblePixelCount = 0;
  let minX = width;
  let minY = height;
  let maxX = -1;
  let maxY = -1;

  for (let y = 0; y < height; y++) {
    const rowOffset = y * width;
    for (let x = 0; x < width; x++) {
      const idx = rowOffset + x;
      const rgbaIdx = idx * 4;
      const lum = rgba[rgbaIdx] ?? 0;
      const a = rgba[rgbaIdx + 3] ?? 255;
      if (lum >= 128 && a >= 128) {
        alpha[idx] = 255;
        visiblePixelCount += 1;
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      }
    }
  }

  const extent: ExtentBox | null =
    maxX >= minX && maxY >= minY && width > 0 && height > 0
      ? {
          x: minX / width,
          y: minY / height,
          w: (maxX - minX + 1) / width,
          h: (maxY - minY + 1) / height,
        }
      : null;

  return {
    width,
    height,
    alpha,
    visiblePixelCount,
    totalImagePixels: total,
    extent,
  };
}

async function fetchMaskBlob(url: string): Promise<Blob | null> {
  try {
    const response = await fetch(url, { credentials: "same-origin" });
    return response.ok ? await response.blob() : null;
  } catch {
    return null;
  }
}

const canObjectUrl = () => typeof URL !== "undefined" && typeof URL.createObjectURL === "function";

function releaseObjectUrl(objectUrl: string | null) {
  if (objectUrl && typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") {
    URL.revokeObjectURL(objectUrl);
  }
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const el = new Image();
    el.onload = () => resolve(el);
    el.onerror = () => reject(new Error("Mask image load failed"));
    el.src = src;
  });
}

/**
 * Draw the mask image onto the canvas with whichever decoder exists. Returns the bitmap to close
 * afterwards (if one was made), or "unsupported" when the browser has no way to decode it.
 */
async function drawMask(
  canvas: HTMLCanvasElement,
  ctx: CanvasRenderingContext2D,
  blob: Blob,
  objectUrl: string | null,
): Promise<ImageBitmap | null | "unsupported"> {
  if (typeof createImageBitmap === "function") {
    const bitmap = await createImageBitmap(blob);
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    ctx.drawImage(bitmap, 0, 0);
    return bitmap;
  }
  if (!objectUrl) return "unsupported";
  const img = await loadImage(objectUrl);
  canvas.width = img.naturalWidth || img.width;
  canvas.height = img.naturalHeight || img.height;
  ctx.drawImage(img, 0, 0);
  return null;
}

async function decodePngFromUrl(url: string): Promise<DecodedMask | null> {
  if (typeof document === "undefined" || typeof fetch !== "function") return null;
  const blob = await fetchMaskBlob(url);
  if (!blob) return null;
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) return null;

  let bitmap: ImageBitmap | null = null;
  const objectUrl = canObjectUrl() ? URL.createObjectURL(blob) : null;
  try {
    const drawn = await drawMask(canvas, ctx, blob, objectUrl);
    if (drawn === "unsupported") return null;
    bitmap = drawn;
    if (canvas.width <= 0 || canvas.height <= 0) {
      releaseObjectUrl(objectUrl);
      return null;
    }
    const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height);
    const decoded = buildDecodedMask(canvas.width, canvas.height, imageData.data);
    decoded.objectUrl = objectUrl;
    return decoded;
  } catch {
    releaseObjectUrl(objectUrl);
    return null;
  } finally {
    bitmap?.close?.();
  }
}

export function loadDecodedMask(cacheKey: string, url: string): Promise<DecodedMask | null> {
  if (resolvedCache.has(cacheKey)) {
    return Promise.resolve(resolvedCache.get(cacheKey) ?? null);
  }
  const existing = inflightCache.get(cacheKey);
  if (existing) return existing;
  const pending = decodePngFromUrl(url).then((decoded) => {
    inflightCache.delete(cacheKey);
    remember(cacheKey, decoded);
    return decoded;
  });
  inflightCache.set(cacheKey, pending);
  return pending;
}

/** Test-only helper for seeding decoded raster masks without browser canvas codecs. */
export function _seedMaskCacheForTest(cacheKey: string, mask: DecodedMask | null) {
  remember(cacheKey, mask);
}

export function _clearMaskCacheForTest() {
  for (const entry of resolvedCache.values()) revokeMaskUrl(entry);
  resolvedCache.clear();
  inflightCache.clear();
}

export function maskCacheKey(prediction: Prediction): string {
  const m = prediction.mask;
  return `${prediction.id}:${m?.width ?? 0}x${m?.height ?? 0}`;
}

export function useMaskTelemetry(
  orgId: string,
  predictions: Prediction[],
  enabled = true,
): Map<string, DecodedMask> {
  const [asyncMasks, setAsyncMasks] = useState<Map<string, DecodedMask>>(() => new Map());

  const targets = predictions.filter((p) => p.mask !== null);
  const signature = targets.map((p) => maskCacheKey(p)).join("|");

  useEffect(() => {
    if (!enabled || targets.length === 0) return;
    let cancelled = false;
    let flushTimer: ReturnType<typeof setTimeout> | null = null;
    const pendingBatch = new Map<string, DecodedMask>();

    const flush = () => {
      flushTimer = null;
      if (cancelled || pendingBatch.size === 0) return;
      const snapshot = new Map(pendingBatch);
      pendingBatch.clear();
      setAsyncMasks((prev) => {
        let changed = false;
        const next = new Map(prev);
        for (const [id, decoded] of snapshot) {
          if (next.get(id) !== decoded) {
            next.set(id, decoded);
            changed = true;
          }
        }
        return changed ? next : prev;
      });
    };

    const tasks = targets.map(async (p) => {
      const key = maskCacheKey(p);
      if (resolvedCache.has(key)) return;
      const url = maskSourceUrl(orgId, p);
      if (!url) return;
      const decoded = await loadDecodedMask(key, url);
      if (cancelled || !decoded) return;
      pendingBatch.set(p.id, decoded);
      if (flushTimer === null) {
        flushTimer = setTimeout(flush, 40);
      }
    });

    void Promise.allSettled(tasks).then(() => {
      if (flushTimer !== null) {
        clearTimeout(flushTimer);
        flushTimer = null;
      }
      flush();
    });

    return () => {
      cancelled = true;
      if (flushTimer !== null) clearTimeout(flushTimer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId, enabled, signature]);

  const combined = new Map<string, DecodedMask>(asyncMasks);
  if (enabled) {
    for (const p of targets) {
      const cached = resolvedCache.get(maskCacheKey(p));
      if (cached) combined.set(p.id, cached);
    }
  }
  return combined;
}

function pointInPolygon(u: number, v: number, polygon: Polygon): boolean {
  let inside = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const [xi, yi] = polygon[i]!;
    const [xj, yj] = polygon[j]!;
    const intersect = yi > v !== yj > v && u < ((xj - xi) * (v - yi)) / (yj - yi || 1e-12) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

function hitWeight(p: Prediction, decoded: DecodedMask | undefined): number {
  const isContainer = currentLabel(p) === "container" ? 1 : 0;
  const fraction =
    decoded && decoded.totalImagePixels > 0
      ? decoded.visiblePixelCount / decoded.totalImagePixels
      : (p.area_fraction ?? 1);
  return isContainer * 10 + fraction;
}

/** True when the pixel under the point is part of the decoded mask. */
function maskContains(decoded: DecodedMask, u: number, v: number): boolean {
  const px = Math.min(decoded.width - 1, Math.max(0, Math.floor(u * decoded.width)));
  const py = Math.min(decoded.height - 1, Math.max(0, Math.floor(v * decoded.height)));
  return (decoded.alpha[py * decoded.width + px] ?? 0) > 0;
}

/** True when the point is inside the prediction's outline or box (the corrected one, if any). */
function shapeContains(p: Prediction, u: number, v: number): boolean {
  const corrected =
    p.current_review?.decision === "corrected" ? p.current_review.corrected_payload : null;
  const polygons = asPolygons(corrected?.["polygons"]) ?? asPolygons(p.polygons);
  if (polygons?.some((poly) => pointInPolygon(u, v, poly))) return true;
  const box = asBox(corrected?.["bbox"]) ?? asBox(p.bbox);
  return Boolean(box && u >= box.x && u <= box.x + box.w && v >= box.y && v <= box.y + box.h);
}

/** How "deep" a hit is for ordering (smaller regions win), or null when the point misses. */
function hitWeightAt(p: Prediction, u: number, v: number, decoded: DecodedMask | undefined) {
  if (p.type === "composition" || p.review_status === "rejected") return null;
  if (decoded && decoded.width > 0 && decoded.height > 0) {
    return maskContains(decoded, u, v) ? hitWeight(p, decoded) : null;
  }
  return shapeContains(p, u, v) ? hitWeight(p, undefined) : null;
}

/**
 * Given normalised photograph coordinates (u, v in [0, 1]), return matching
 * active predictions ordered from most specific material region to broad container.
 */
export function hitTestPredictions(
  u: number,
  v: number,
  predictions: Prediction[],
  decodedMasks: Map<string, DecodedMask>,
): Prediction[] {
  if (u < 0 || u > 1 || v < 0 || v > 1) return [];
  const hits: { prediction: Prediction; weight: number; index: number }[] = [];
  predictions.forEach((p, index) => {
    const weight = hitWeightAt(p, u, v, decodedMasks.get(p.id));
    if (weight !== null) hits.push({ prediction: p, weight, index });
  });
  hits.sort((a, b) => a.weight - b.weight || a.index - b.index);
  return hits.map((h) => h.prediction);
}
