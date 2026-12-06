import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";

import { isApiError } from "../../api/problem";
import { tStandalone } from "../../i18n/I18nProvider";
import { invalidateResources } from "../common/paging";

import {
  abortAsset,
  createBatch,
  uploadFile,
  xhrTransport,
  type Job,
  type Target,
  type Transport,
  type UploadItem,
} from "./uploader";

const TYPES: Record<string, string> = {
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  png: "image/png",
  webp: "image/webp",
  heic: "image/heic",
  mp4: "video/mp4",
  mov: "video/quicktime",
  pdf: "application/pdf",
};
const IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp", "image/heic"];
export const VIDEO_TYPES = ["video/mp4", "video/quicktime"];
/** Mirrors the server's default limits; the server remains the authority. */
export const MAX_BYTES = 25 * 1024 * 1024;
export const MAX_VIDEO_BYTES = 500 * 1024 * 1024;
export const MAX_VIDEO_DURATION_S = 300;

/** Types a target accepts: inspections take images & videos; a load takes documents. */
export const acceptedFor = (target: Target): string[] =>
  "inspectionId" in target ? [...IMAGE_TYPES, ...VIDEO_TYPES] : [...IMAGE_TYPES, "application/pdf"];

const MIME_ALIASES: Record<string, string> = {
  "image/jpg": "image/jpeg",
  "video/x-quicktime": "video/quicktime",
};

/** The browser often leaves ``file.type`` empty (HEIC / MOV especially): fall back to the extension. */
export function contentTypeOf(file: File): string | null {
  const normalized = MIME_ALIASES[file.type] ?? file.type;
  if (normalized && Object.values(TYPES).includes(normalized)) return normalized;
  const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
  return TYPES[ext] ?? null;
}

export function isVideoType(contentType: string): boolean {
  return VIDEO_TYPES.includes(contentType);
}

/** Read video duration from browser metadata without decoding or buffering the whole file. */
async function probeVideoDuration(
  file: File,
): Promise<{ durationSec?: number; previewUrl?: string }> {
  if (typeof URL === "undefined" || typeof URL.createObjectURL !== "function") return {};
  if (typeof document === "undefined") return {};
  const previewUrl = URL.createObjectURL(file);
  try {
    const durationSec = await new Promise<number | undefined>((resolve) => {
      const el = document.createElement("video");
      let settled = false;
      const finish = (dur: number | undefined) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        el.removeAttribute("src");
        el.load?.();
        resolve(dur);
      };
      const timer = setTimeout(() => finish(undefined), 800);
      el.preload = "metadata";
      el.onloadedmetadata = () =>
        finish(Number.isFinite(el.duration) && el.duration > 0 ? el.duration : undefined);
      el.onerror = () => finish(undefined);
      el.src = previewUrl;
    });
    return { ...(durationSec !== undefined ? { durationSec } : {}), previewUrl };
  } catch {
    return { previewUrl };
  }
}

interface Options {
  orgId: string;
  target: Target;
  transport?: Transport;
  pollMs?: number;
}

/**
 * Uploads for one inspection or load. Transfers belong to the page that started them:
 * leaving it (or switching organisation, which remounts the page) aborts them.
 */
export function useUploads({ orgId, target, transport = xhrTransport, pollMs = 2000 }: Options) {
  const client = useQueryClient();
  const [items, setItems] = useState<UploadItem[]>([]);
  const [refused, setRefused] = useState<string[]>([]);
  const controller = useRef(new AbortController());
  const jobs = useRef(new Map<string, Job>());
  const previewUrls = useRef(new Map<string, string>());
  const cancelled = useRef(new Set<string>());
  const chain = useRef<Promise<void>>(Promise.resolve());
  const controllers = useRef(new Map<string, AbortController>()).current;

  useEffect(() => {
    const current = new AbortController();
    controller.current = current;
    const urls = previewUrls.current;
    return () => {
      current.abort();
      for (const url of urls.values()) {
        URL.revokeObjectURL(url);
      }
      urls.clear();
    };
  }, []);

  const patch = useCallback((id: string, change: Partial<UploadItem>) => {
    setItems((all) => all.map((i) => (i.id === id ? { ...i, ...change } : i)));
  }, []);

  const run = useCallback(
    (job: Job) => {
      const signal = controller.current.signal;
      const task = chain.current.then(async () => {
        if (signal.aborted || cancelled.current.has(job.id)) return;
        const own = new AbortController();
        const stop = () => own.abort();
        signal.addEventListener("abort", stop, { once: true });
        jobs.current.set(job.id, job);
        controllers.set(job.id, own);
        await uploadFile(
          {
            orgId,
            transport,
            signal: own.signal,
            pollMs,
            report: (change) => {
              if (!signal.aborted && !own.signal.aborted) patch(job.id, change);
            },
          },
          job,
        );
        controllers.delete(job.id);
        signal.removeEventListener("abort", stop);
        if (cancelled.current.has(job.id) && job.mediaId && !signal.aborted) {
          await abortAsset(orgId, job.mediaId).catch(() => undefined);
        }
        if (!signal.aborted) void invalidateResources(client, orgId, "media");
      });
      chain.current = task.catch(() => undefined);
    },
    [orgId, transport, pollMs, patch, client, controllers],
  );

  const enqueueValidated = useCallback(
    (
      accepted: {
        file: File;
        contentType: string;
        kind: "image" | "video" | "document";
        previewUrl?: string;
        durationSec?: number;
      }[],
      refusals: string[],
    ) => {
      setRefused(refusals);
      if (accepted.length === 0) return;
      const batch = createBatch(target, accepted);
      const created = accepted.map(({ file }, index): Job => ({
        id: `${batch.key}-${index}`,
        file,
        index,
        batch,
        completedParts: new Set(),
      }));
      accepted.forEach((entry, index) => {
        if (entry.previewUrl) previewUrls.current.set(created[index]!.id, entry.previewUrl);
      });
      setItems((all) => [
        ...all,
        ...created.map((j, idx): UploadItem => ({
          id: j.id,
          name: j.file.name,
          kind: accepted[idx]!.kind,
          size: j.file.size,
          phase: "queued",
          loaded: 0,
          ...(accepted[idx]!.previewUrl ? { previewUrl: accepted[idx]!.previewUrl } : {}),
          ...(accepted[idx]!.durationSec !== undefined
            ? { durationSec: accepted[idx]!.durationSec }
            : {}),
        })),
      ]);
      created.forEach(run);
    },
    [target, run],
  );

  const add = useCallback(
    (files: File[]) => {
      const refusals: string[] = [];
      const syncAccepted: {
        file: File;
        contentType: string;
        kind: "image" | "video" | "document";
      }[] = [];
      const videosToProbe: { file: File; contentType: string }[] = [];
      const allowed = acceptedFor(target);
      const isLoad = "loadId" in target;

      for (const file of files) {
        const contentType = contentTypeOf(file);
        if (!contentType || !allowed.includes(contentType)) {
          refusals.push(tStandalone("media.errors.unsupportedType", { name: file.name }));
        } else if (file.size === 0) {
          refusals.push(tStandalone("media.errors.emptyFile", { name: file.name }));
        } else if (isVideoType(contentType)) {
          if (file.size > MAX_VIDEO_BYTES) {
            refusals.push(
              tStandalone("media.errors.tooLargeVideo", {
                name: file.name,
                maxMb: Math.round(MAX_VIDEO_BYTES / 1024 / 1024),
              }),
            );
          } else {
            videosToProbe.push({ file, contentType });
          }
        } else if (file.size > MAX_BYTES) {
          refusals.push(
            tStandalone("media.errors.tooLargeFile", {
              name: file.name,
              maxMb: Math.round(MAX_BYTES / 1024 / 1024),
            }),
          );
        } else {
          syncAccepted.push({
            file,
            contentType,
            kind: isLoad ? "document" : "image",
          });
        }
      }

      if (videosToProbe.length === 0) {
        enqueueValidated(syncAccepted, refusals);
        return;
      }

      void (async () => {
        const readyList: {
          file: File;
          contentType: string;
          kind: "image" | "video" | "document";
          previewUrl?: string;
          durationSec?: number;
        }[] = [...syncAccepted];
        const allRefusals = [...refusals];
        for (const v of videosToProbe) {
          const meta = await probeVideoDuration(v.file);
          if (meta.durationSec !== undefined && meta.durationSec > MAX_VIDEO_DURATION_S) {
            if (meta.previewUrl) URL.revokeObjectURL(meta.previewUrl);
            allRefusals.push(
              tStandalone("media.errors.tooLongVideo", {
                name: v.file.name,
                maxMin: Math.round(MAX_VIDEO_DURATION_S / 60),
              }),
            );
            continue;
          }
          readyList.push({
            file: v.file,
            contentType: v.contentType,
            kind: "video",
            ...(meta.previewUrl ? { previewUrl: meta.previewUrl } : {}),
            ...(meta.durationSec !== undefined ? { durationSec: meta.durationSec } : {}),
          });
        }
        if (!controller.current.signal.aborted) {
          enqueueValidated(readyList, allRefusals);
        }
      })();
    },
    [target, enqueueValidated],
  );

  const retry = useCallback(
    (id: string) => {
      const job = jobs.current.get(id);
      if (!job) return;
      patch(id, { phase: "queued", error: "", retriable: false });
      run(job);
    },
    [patch, run],
  );

  const cancel = useCallback(
    async (id: string) => {
      const job = jobs.current.get(id);
      cancelled.current.add(id);
      controllers.get(id)?.abort();
      const mediaId = job?.mediaId;
      patch(id, {
        phase: "cancelled",
        error: tStandalone("media.errors.cancelled"),
        retriable: false,
      });
      if (mediaId) {
        try {
          await abortAsset(orgId, mediaId);
        } catch (e) {
          if (!isApiError(e))
            patch(id, { error: tStandalone("media.errors.cancelledServerCleanup") });
        }
        void invalidateResources(client, orgId, "media");
      }
    },
    [client, controllers, orgId, patch],
  );

  const dismiss = useCallback((id: string) => {
    const url = previewUrls.current.get(id);
    if (url) {
      URL.revokeObjectURL(url);
      previewUrls.current.delete(id);
    }
    jobs.current.delete(id);
    setItems((all) => all.filter((i) => i.id !== id));
  }, []);

  return { items, refused, add, retry, cancel, dismiss };
}
