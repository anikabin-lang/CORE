import { useRef, useState } from "react";

import { useI18n } from "../../i18n/I18nProvider";

import { clampBox, type Box } from "./geometry";
import styles from "./review.module.css";
import { pointInElement } from "./viewerLogic";

type Drag = { origin: [number, number]; box: Box };

const STEP = 0.02;
const MIN_SIZE = 0.01;
const START_BOX: Box = { x: 0.25, y: 0.25, w: 0.3, h: 0.3 };

/** Arrow keys move the outline; with Shift they resize it. */
const MOVE: Record<string, (b: Box) => Box> = {
  ArrowRight: (b) => ({ ...b, x: Math.min(1 - b.w, b.x + STEP) }),
  ArrowLeft: (b) => ({ ...b, x: Math.max(0, b.x - STEP) }),
  ArrowDown: (b) => ({ ...b, y: Math.min(1 - b.h, b.y + STEP) }),
  ArrowUp: (b) => ({ ...b, y: Math.max(0, b.y - STEP) }),
};
const RESIZE: Record<string, (b: Box) => Box> = {
  ArrowRight: (b) => ({ ...b, w: Math.min(1 - b.x, b.w + STEP) }),
  ArrowLeft: (b) => ({ ...b, w: Math.max(0.02, b.w - STEP) }),
  ArrowDown: (b) => ({ ...b, h: Math.min(1 - b.y, b.h + STEP) }),
  ArrowUp: (b) => ({ ...b, h: Math.max(0.02, b.h - STEP) }),
};

function isDrawable(box: Box | null): box is Box {
  return box !== null && box.w >= MIN_SIZE && box.h >= MIN_SIZE;
}

function boxBetween([x1, y1]: [number, number], [x2, y2]: [number, number]): Box {
  return {
    x: Math.min(x1, x2),
    y: Math.min(y1, y2),
    w: Math.abs(x2 - x1),
    h: Math.abs(y2 - y1),
  };
}

/** The outline after a key press, or null when the key does not change it. */
function boxAfterKey(base: Box, key: string, shift: boolean): Box | null {
  const change = (shift ? RESIZE : MOVE)[key];
  return change ? change(base) : null;
}

/** A transparent layer over the photograph for outlining a missed detection, by mouse or keyboard. */
export function DrawLayer({
  box,
  onChange,
  onEnd,
}: {
  box: Box | null;
  onChange: (box: Box) => void;
  onEnd: () => void;
}) {
  const { t } = useI18n();
  const layer = useRef<HTMLDivElement>(null);
  const [drag, setDrag] = useState<Drag | null>(null);

  const down = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0 || !layer.current) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const pt = pointInElement(layer.current, e.clientX, e.clientY);
    const next = { x: pt[0], y: pt[1], w: 0, h: 0 };
    setDrag({ origin: pt, box: next });
    onChange(next);
  };

  const move = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!drag || !layer.current) return;
    const next = boxBetween(drag.origin, pointInElement(layer.current, e.clientX, e.clientY));
    setDrag({ ...drag, box: next });
    onChange(next);
  };

  const up = () => {
    if (!drag) return;
    setDrag(null);
    if (isDrawable(box)) onEnd();
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const base = box ?? START_BOX;
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      if (isDrawable(base)) onEnd();
      return;
    }
    const next = boxAfterKey(base, e.key, e.shiftKey);
    if (next) {
      e.preventDefault();
      onChange(clampBox(next));
    }
  };

  return (
    <div
      ref={layer}
      tabIndex={0}
      role="application"
      className={styles.drawLayer}
      aria-label={t("review.dragToOutlineAria")}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={up}
      onKeyDown={onKeyDown}
    />
  );
}
