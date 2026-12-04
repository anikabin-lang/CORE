import type { CSSProperties } from "react";

import {
  STATE_TEXT,
  addedShape,
  currentLabel,
  humanLabel,
  shapesOf,
  type Box,
  type OverlayState,
  type Polygon,
} from "./geometry";
import type { Prediction, Review } from "./queries";
import styles from "./review.module.css";
import { classOf } from "./taxonomy";

/** A numbered marker per shape, shared by the overlay and the prediction list. */
export interface Marked<T> {
  mark: string;
  item: T;
}

const points = (polygon: Polygon) => polygon.map(([x, y]) => `${x},${y}`).join(" ");

function Shape({
  state,
  box,
  polygons,
  variant = "current",
  title,
}: {
  state: OverlayState;
  box: Box | null;
  polygons: Polygon[] | null;
  variant?: "current" | "original";
  title: string;
}) {
  const cls = `${styles.shape} ${styles[`shape_${state}`]} ${variant === "original" ? styles.shapeOriginal : ""}`;
  return (
    <g className={cls} data-state={state} data-variant={variant}>
      <title>{title}</title>
      {polygons
        ? polygons.map((p, i) => (
            <g key={i}>
              <polygon className={styles.halo} points={points(p)} />
              <polygon className={styles.stroke} points={points(p)} />
            </g>
          ))
        : box && (
            <>
              <rect className={styles.halo} x={box.x} y={box.y} width={box.w} height={box.h} />
              <rect className={styles.stroke} x={box.x} y={box.y} width={box.w} height={box.h} />
            </>
          )}
    </g>
  );
}

/** Where a shape's number sits: its top-left corner. */
function anchor(box: Box | null, polygons: Polygon[] | null): { x: number; y: number } | null {
  if (box) return { x: box.x, y: box.y };
  const first = polygons?.[0];
  if (!first) return null;
  return {
    x: Math.min(...first.map((p) => p[0])),
    y: Math.min(...first.map((p) => p[1])),
  };
}

function Marker({
  mark,
  state,
  at,
}: {
  mark: string;
  state: OverlayState;
  at: { x: number; y: number };
}) {
  const style: CSSProperties = { left: `${at.x * 100}%`, top: `${at.y * 100}%` };
  return (
    <span
      className={`${styles.marker} ${styles[`marker_${state}`]}`}
      style={style}
      aria-hidden="true"
    >
      {mark}
    </span>
  );
}

/**
 * Predictions and human-added detections drawn over the photograph, in the image's
 * own 0–1 frame. Colour and line style differ by state, and every shape also has a
 * number that the text list beside the image explains.
 */
export function Overlay({
  predictions,
  added,
  draft,
  maskOpacity,
}: {
  predictions: Marked<Prediction>[];
  added: Marked<Review>[];
  draft: Box | null;
  /** Opacity of class-coloured masks; masks of other taxonomies keep their review-state style. */
  maskOpacity?: number;
}) {
  return (
    <div className={styles.overlay}>
      {predictions.map(({ item: p }) =>
        p.type === "region" && !asPolygonsShown(p) && p.mask?.url ? (
          <div
            key={`mask-${p.id}`}
            data-label={currentLabel(p)}
            className={`${styles.mask} ${styles[`mask_${p.review_status}`]}`}
            style={maskStyle(p, p.mask.url, maskOpacity)}
          />
        ) : null,
      )}
      <svg viewBox="0 0 1 1" preserveAspectRatio="none" className={styles.svg} aria-hidden="true">
        {predictions.map(({ mark, item: p }) => {
          const s = shapesOf(p);
          const label = humanLabel(currentLabel(p));
          const correctedShape = s.correctedBox ?? s.correctedPolygons;
          return (
            <g key={p.id}>
              {correctedShape ? (
                <>
                  <Shape
                    state="corrected"
                    variant="original"
                    box={s.box}
                    polygons={s.polygons}
                    title={`${mark}: shape the model predicted`}
                  />
                  <Shape
                    state="corrected"
                    box={s.correctedBox}
                    polygons={s.correctedPolygons}
                    title={`${mark}: ${label}, ${STATE_TEXT.corrected}`}
                  />
                </>
              ) : (
                <Shape
                  state={p.review_status}
                  box={s.box}
                  polygons={s.polygons}
                  title={`${mark}: ${label}, ${STATE_TEXT[p.review_status]}`}
                />
              )}
            </g>
          );
        })}
        {added.map(({ mark, item: r }) => {
          const s = addedShape(r);
          return (
            <Shape
              key={r.id}
              state="added"
              box={s.box}
              polygons={s.polygons}
              title={`${mark}: ${humanLabel(r.corrected_label)}, ${STATE_TEXT.added}`}
            />
          );
        })}
        {draft ? (
          <rect className={styles.draft} x={draft.x} y={draft.y} width={draft.w} height={draft.h} />
        ) : null}
      </svg>
      {predictions.map(({ mark, item: p }) => {
        const s = shapesOf(p);
        const at = anchor(s.correctedBox ?? s.box, s.correctedPolygons ?? s.polygons);
        return at ? <Marker key={p.id} mark={mark} state={p.review_status} at={at} /> : null;
      })}
      {added.map(({ mark, item: r }) => {
        const s = addedShape(r);
        const at = anchor(s.box, s.polygons);
        return at ? <Marker key={r.id} mark={mark} state="added" at={at} /> : null;
      })}
    </div>
  );
}

const asPolygonsShown = (p: Prediction) => Boolean(shapesOf(p).polygons);

/** A class of the real model is painted in its own colour (the corrected one, if a reviewer relabelled it). */
function maskStyle(p: Prediction, url: string, opacity: number | undefined): CSSProperties {
  const style: CSSProperties = { maskImage: `url("${url}")`, WebkitMaskImage: `url("${url}")` };
  const cls = classOf(p, currentLabel(p));
  if (!cls || p.review_status === "rejected") return style;
  return { ...style, background: cls.colour, opacity: opacity ?? 0.5 };
}

/** The key to the overlay, in words; the colours only repeat what it says. */
export function OverlayLegend() {
  const states: OverlayState[] = ["unreviewed", "accepted", "corrected", "rejected", "added"];
  return (
    <ul className={styles.legend} aria-label="Overlay key">
      {states.map((s) => (
        <li key={s}>
          <svg viewBox="0 0 24 12" className={styles.legendSwatch} aria-hidden="true">
            <g className={`${styles.shape} ${styles[`shape_${s}`]}`}>
              <line className={styles.halo} x1="1" y1="6" x2="23" y2="6" />
              <line className={styles.stroke} x1="1" y1="6" x2="23" y2="6" />
            </g>
          </svg>
          {STATE_TEXT[s]}
        </li>
      ))}
    </ul>
  );
}
