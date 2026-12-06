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
}

const MAX_CACHE_ENTRIES = 48;
const resolvedCache = new Map<string, DecodedMask | null>();
const inflightCache = new Map<string, Promise<DecodedMask | null>>();

function remember(key: string, value: DecodedMask | null) {
  if (resolvedCache.has(key)) resolvedCache.delete(key);
  resolvedCache.set(key, value);
  while (resolvedCache.size > MAX_CACHE_ENTRIES) {
    const oldest = resolvedCache.keys().next().value;
    if (oldest === undefined) break;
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

async function decodePngFromUrl(url: string): Promise<DecodedMask | null> {
  if (typeof document === "undefined" || typeof fetch !== "function") return null;
  let response: Response;
  try {
    response = await fetch(url, { credentials: "same-origin" });
  } catch {
    return null;
  }
  if (!response.ok) return null;
  const blob = await response.blob();
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) return null;

  let bitmap: ImageBitmap | null = null;
  try {
    if (typeof createImageBitmap === "function") {
      bitmap = await createImageBitmap(blob);
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
      ctx.drawImage(bitmap, 0, 0);
    } else if (typeof URL !== "undefined" && typeof URL.createObjectURL === "function") {
      const objectUrl = URL.createObjectURL(blob);
      try {
        const img = await new Promise<HTMLImageElement>((resolve, reject) => {
          const el = new Image();
          el.onload = () => resolve(el);
          el.onerror = () => reject(new Error("Mask image load failed"));
          el.src = objectUrl;
        });
        canvas.width = img.naturalWidth || img.width;
        canvas.height = img.naturalHeight || img.height;
        ctx.drawImage(img, 0, 0);
      } finally {
        URL.revokeObjectURL(objectUrl);
      }
    } else {
      return null;
    }
    if (canvas.width <= 0 || canvas.height <= 0) return null;
    const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height);
    return buildDecodedMask(canvas.width, canvas.height, imageData.data);
  } catch {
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

    for (const p of targets) {
      const key = maskCacheKey(p);
      if (resolvedCache.has(key)) continue;
      const url = maskSourceUrl(orgId, p);
      if (!url) continue;
      void loadDecodedMask(key, url).then((decoded) => {
        if (cancelled || !decoded) return;
        setAsyncMasks((prev) => {
          if (prev.get(p.id) === decoded) return prev;
          const next = new Map(prev);
          next.set(p.id, decoded);
          return next;
        });
      });
    }

    return () => {
      cancelled = true;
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
    if (p.type === "composition" || p.review_status === "rejected") return;
    const decoded = decodedMasks.get(p.id);
    if (decoded && decoded.width > 0 && decoded.height > 0) {
      const px = Math.min(decoded.width - 1, Math.max(0, Math.floor(u * decoded.width)));
      const py = Math.min(decoded.height - 1, Math.max(0, Math.floor(v * decoded.height)));
      if ((decoded.alpha[py * decoded.width + px] ?? 0) > 0) {
        hits.push({ prediction: p, weight: hitWeight(p, decoded), index });
      }
      return;
    }

    const corrected =
      p.current_review?.decision === "corrected" ? p.current_review.corrected_payload : null;
    const polygons = asPolygons(corrected?.["polygons"]) ?? asPolygons(p.polygons);
    if (polygons && polygons.some((poly) => pointInPolygon(u, v, poly))) {
      hits.push({ prediction: p, weight: hitWeight(p, undefined), index });
      return;
    }
    const box = asBox(corrected?.["bbox"]) ?? asBox(p.bbox);
    if (box && u >= box.x && u <= box.x + box.w && v >= box.y && v <= box.y + box.h) {
      hits.push({ prediction: p, weight: hitWeight(p, undefined), index });
    }
  });

  hits.sort((a, b) => a.weight - b.weight || a.index - b.index);
  return hits.map((h) => h.prediction);
}
