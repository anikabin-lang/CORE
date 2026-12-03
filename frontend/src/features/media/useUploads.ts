import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";

import { isApiError } from "../../api/problem";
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
  pdf: "application/pdf",
};
const IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp", "image/heic"];
/** Mirrors the server's default limit; the server remains the authority. */
export const MAX_BYTES = 25 * 1024 * 1024;

/** Types a target accepts: inspections take images; a load takes documents (PDF or a photographed page). */
export const acceptedFor = (target: Target): string[] =>
  "inspectionId" in target ? IMAGE_TYPES : [...IMAGE_TYPES, "application/pdf"];

/** The browser often leaves ``file.type`` empty (HEIC especially): fall back to the extension. */
export function contentTypeOf(file: File): string | null {
  if (file.type && Object.values(TYPES).includes(file.type)) return file.type;
  const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
  return TYPES[ext] ?? null;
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
  const cancelled = useRef(new Set<string>());
  const chain = useRef<Promise<void>>(Promise.resolve());
  const controllers = useRef(new Map<string, AbortController>()).current;

  useEffect(() => {
    const current = new AbortController();
    controller.current = current;
    return () => current.abort(); // StrictMode remounts get a fresh controller
  }, []);

  const patch = useCallback((id: string, change: Partial<UploadItem>) => {
    setItems((all) => all.map((i) => (i.id === id ? { ...i, ...change } : i)));
  }, []);

  const run = useCallback(
    (job: Job) => {
      const signal = controller.current.signal;
      const task = chain.current.then(async () => {
        if (signal.aborted || cancelled.current.has(job.id)) return;
        // each file gets its own signal so a single cancel does not stop the others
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
              // a cancelled file must not be revived by a late report from its own engine
              if (!signal.aborted && !own.signal.aborted) patch(job.id, change);
            },
          },
          job,
        );
        controllers.delete(job.id);
        signal.removeEventListener("abort", stop);
        // cancelled before the asset id was known: tell the server now (safe to repeat)
        if (cancelled.current.has(job.id) && job.mediaId && !signal.aborted) {
          await abortAsset(orgId, job.mediaId).catch(() => undefined);
        }
        if (!signal.aborted) void invalidateResources(client, orgId, "media");
      });
      chain.current = task.catch(() => undefined);
    },
    [orgId, transport, pollMs, patch, client, controllers],
  );

  const add = useCallback(
    (files: File[]) => {
      const refusals: string[] = [];
      const accepted: { file: File; contentType: string }[] = [];
      const allowed = acceptedFor(target);
      for (const file of files) {
        const contentType = contentTypeOf(file);
        if (!contentType || !allowed.includes(contentType)) {
          refusals.push(`${file.name}: this file type cannot be attached here.`);
        } else if (file.size === 0) {
          refusals.push(`${file.name}: the file is empty.`);
        } else if (file.size > MAX_BYTES) {
          refusals.push(`${file.name}: larger than ${MAX_BYTES / 1024 / 1024} MB.`);
        } else accepted.push({ file, contentType });
      }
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
      setItems((all) => [
        ...all,
        ...created.map((j): UploadItem => ({
          id: j.id,
          name: j.file.name,
          size: j.file.size,
          phase: "queued",
          loaded: 0,
        })),
      ]);
      created.forEach(run);
    },
    [target, run],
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
      patch(id, { phase: "cancelled", error: "Cancelled.", retriable: false });
      if (mediaId) {
        try {
          await abortAsset(orgId, mediaId);
        } catch (e) {
          // already uploaded or closed: the list shows the real state
          if (!isApiError(e))
            patch(id, { error: "Cancelled here; the server will clean up the rest." });
        }
        void invalidateResources(client, orgId, "media");
      }
    },
    [client, controllers, orgId, patch],
  );

  const dismiss = useCallback((id: string) => {
    jobs.current.delete(id);
    setItems((all) => all.filter((i) => i.id !== id));
  }, []);

  return { items, refused, add, retry, cancel, dismiss };
}
