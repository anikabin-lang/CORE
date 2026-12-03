import { api, unwrap } from "../../api/client";
import { isApiError } from "../../api/problem";
import type { components } from "../../api/schema";
import type { Media, UploadInstructions } from "../../api/types";

/**
 * Direct-to-storage uploads (FILE_STORAGE_AND_MEDIA.md §3). The API is only asked
 * for instructions and told when the bytes are there; the bytes themselves go to
 * the signed URLs, never through the API. Nothing here logs or renders a signed URL.
 */
type IntentBody = components["schemas"]["UploadIntentCreate"];

export type Target = { inspectionId: string } | { loadId: string };

export type Phase =
  | "queued"
  | "hashing"
  | "requesting"
  | "uploading"
  | "completing"
  | "processing"
  | "ready"
  | "failed"
  | "expired"
  | "cancelled";

export interface UploadItem {
  id: string;
  name: string;
  size: number;
  phase: Phase;
  loaded: number;
  error?: string;
  /** Set when the failure can be retried without creating another asset. */
  retriable?: boolean;
  mediaId?: string;
}

/** One upload intent. Its key and body are kept verbatim: a replay must be identical. */
export interface Batch {
  key: string;
  body: IntentBody;
  inflight?: Promise<UploadInstructions[]> | undefined;
  instructions?: UploadInstructions[] | undefined;
}

export interface Job {
  id: string;
  file: File;
  index: number;
  batch: Batch;
  mediaId?: string;
  sha256?: string;
  completedParts: Set<number>;
  /** True once an attempt has run: a later attempt asks for fresh URLs. */
  started?: boolean;
}

export interface PutRequest {
  url: string;
  headers: Record<string, string>;
  body: Blob;
  signal: AbortSignal;
  onProgress: (loaded: number) => void;
}

/** No progress for this long counts as a lost connection (retriable). */
const STALL_MS = 60_000;

/** Sends one signed PUT and resolves to the HTTP status. Replaceable in tests. */
export type Transport = (request: PutRequest) => Promise<number>;

/**
 * XHR rather than fetch: it is the only way to see upload progress. No cookies and
 * no CSRF header: the request is signed, and extra headers would break the signature.
 */
export const createXhrTransport =
  (stallMs: number): Transport =>
  ({ url, headers, body, signal, onProgress }) =>
    new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      let stalled = false;
      let watchdog: ReturnType<typeof setTimeout> | undefined;
      // A transfer that stops making progress would block the files behind it forever.
      const watch = () => {
        clearTimeout(watchdog);
        watchdog = setTimeout(() => {
          stalled = true;
          xhr.abort();
        }, stallMs);
      };
      const done = () => clearTimeout(watchdog);
      xhr.open("PUT", url);
      xhr.withCredentials = false;
      for (const [name, value] of Object.entries(headers)) xhr.setRequestHeader(name, value);
      xhr.upload.onprogress = (e) => {
        watch();
        onProgress(e.loaded);
      };
      xhr.onload = () => {
        done();
        resolve(xhr.status);
      };
      xhr.onerror = () => {
        done();
        reject(new TypeError("network"));
      };
      xhr.onabort = () => {
        done();
        reject(stalled ? new TypeError("stalled") : new DOMException("aborted", "AbortError"));
      };
      signal.addEventListener("abort", () => xhr.abort(), { once: true });
      if (signal.aborted) return xhr.abort();
      watch();
      xhr.send(body);
    });

export const xhrTransport = createXhrTransport(STALL_MS);

export interface Context {
  orgId: string;
  transport: Transport;
  signal: AbortSignal;
  report: (patch: Partial<UploadItem>) => void;
  /** Milliseconds between checks while the server processes an image. */
  pollMs: number;
  now?: () => number;
}

const MAX_REFRESHES = 2;
const MAX_POLLS = 30;

class Closed extends Error {
  constructor(readonly phase: Phase) {
    super(phase);
  }
}
class TransferFailed extends Error {
  constructor(
    message: string,
    readonly retriable: boolean,
  ) {
    super(message);
  }
}
class UrlsStale extends Error {}

export function newIdempotencyKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16)); // works outside secure contexts
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export async function sha256Hex(file: Blob): Promise<string> {
  if (!globalThis.crypto?.subtle) {
    throw new TransferFailed(
      "Checking a file needs a secure (HTTPS) connection. Open CORE over HTTPS to upload.",
      false,
    );
  }
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

function intentBody(target: Target, files: { file: File; contentType: string }[]): IntentBody {
  return {
    ...("inspectionId" in target
      ? { inspection_id: target.inspectionId }
      : { load_id: target.loadId }),
    files: files.map(({ file, contentType }) => ({
      content_type: contentType,
      byte_size: file.size,
      filename: file.name.slice(0, 255) || null,
    })),
  };
}

export function createBatch(target: Target, files: { file: File; contentType: string }[]): Batch {
  return { key: newIdempotencyKey(), body: intentBody(target, files) };
}

/**
 * Instructions for every file of a batch. The first call creates the assets; a later
 * call with ``force`` replays the same key and body, which signs fresh URLs for the
 * same assets and never creates another.
 */
async function instructionsFor(
  ctx: Context,
  batch: Batch,
  force: boolean,
): Promise<UploadInstructions[]> {
  if (!force && batch.instructions) return batch.instructions;
  batch.inflight ??= unwrap(
    api.POST("/api/v1/orgs/{org_id}/media/upload-intents", {
      params: { path: { org_id: ctx.orgId }, header: { "Idempotency-Key": batch.key } },
      body: batch.body,
    }),
  )
    .then((out) => {
      batch.instructions = out.items;
      return out.items;
    })
    .finally(() => {
      batch.inflight = undefined;
    });
  return batch.inflight;
}

const expired = (instr: UploadInstructions, now: () => number) =>
  instr.expires_at != null && Date.parse(instr.expires_at) - now() < 5_000;

function checkAborted(ctx: Context) {
  if (ctx.signal.aborted) throw new DOMException("aborted", "AbortError");
}

async function putOnce(
  ctx: Context,
  request: Omit<PutRequest, "signal" | "onProgress">,
  onProgress: (n: number) => void,
) {
  return ctx.transport({ ...request, signal: ctx.signal, onProgress });
}

/** Send the bytes the instructions describe. Resolves when storage holds them. */
async function transfer(
  ctx: Context,
  job: Job,
  instr: UploadInstructions,
  now: () => number,
): Promise<void> {
  const { file } = job;
  if (instr.method === "PUT" && instr.upload_url) {
    ctx.report({ phase: "uploading", loaded: 0 });
    const status = await putOnce(
      ctx,
      { url: instr.upload_url, headers: instr.headers ?? {}, body: file },
      (loaded) => ctx.report({ loaded }),
    );
    // 412: the write-once guard says the object is already stored (an earlier attempt landed).
    if ((status >= 200 && status < 300) || status === 412) return;
    if (status === 403) throw new UrlsStale();
    throw new TransferFailed(`Storage refused the upload (status ${status}).`, true);
  }
  if (instr.method === "multipart" && instr.parts) {
    let offset = 0;
    let done = 0;
    for (const part of instr.parts) {
      const start = offset;
      offset += part.byte_size;
      if (job.completedParts.has(part.part_number)) {
        done += part.byte_size;
        continue;
      }
      if (expired(instr, now)) throw new UrlsStale();
      ctx.report({ phase: "uploading", loaded: done });
      const status = await putOnce(
        ctx,
        {
          url: part.upload_url,
          headers: instr.headers ?? {},
          body: file.slice(start, start + part.byte_size), // exactly the signed length, original untouched
        },
        (loaded) => ctx.report({ loaded: done + loaded }),
      );
      if (status === 403) throw new UrlsStale();
      if (status < 200 || status >= 300) {
        throw new TransferFailed(
          `Storage refused part ${part.part_number} (status ${status}).`,
          true,
        );
      }
      job.completedParts.add(part.part_number);
      done += part.byte_size;
      ctx.report({ loaded: done });
    }
    return;
  }
  throw new Closed("expired");
}

function settle(ctx: Context, media: Media): Phase {
  if (media.status === "uploaded") {
    return media.processing_status === "queued"
      ? "processing"
      : media.processing_status === "failed"
        ? "failed"
        : "ready";
  }
  if (media.status === "rejected") return "failed";
  if (media.status === "expired") return "expired";
  if (media.status === "cancelled") return "cancelled";
  void ctx;
  return "failed";
}

const REJECTED: Record<string, string> = {
  size_mismatch: "The stored file is not the size that was declared.",
  type_mismatch: "The file content does not match its type.",
  checksum_mismatch: "The file changed during upload (checksum mismatch).",
  content_mismatch: "The file content does not match its type.",
};

function rejectionMessage(media: Media): string {
  const code = media.rejection_code ?? media.processing_error_code;
  return (
    (code && REJECTED[code]) ||
    `The file was not accepted${code ? ` (${code.replaceAll("_", " ")})` : ""}.`
  );
}

async function complete(ctx: Context, job: Job, mediaId: string): Promise<Media> {
  ctx.report({ phase: "completing" });
  return unwrap(
    api.POST("/api/v1/orgs/{org_id}/media/{media_id}/complete", {
      params: { path: { org_id: ctx.orgId, media_id: mediaId } },
      body: { sha256: job.sha256 ?? "" },
    }),
  );
}

async function watchProcessing(ctx: Context, mediaId: string): Promise<Media | null> {
  for (let i = 0; i < MAX_POLLS; i++) {
    await new Promise((r) => setTimeout(r, ctx.pollMs));
    checkAborted(ctx);
    const media = await unwrap(
      api.GET("/api/v1/orgs/{org_id}/media/{media_id}", {
        params: { path: { org_id: ctx.orgId, media_id: mediaId } },
      }),
    );
    if (media.processing_status !== "queued") return media;
  }
  return null;
}

/**
 * One file, start to finish, resumable: a retry calls this again with the same job and
 * continues from what is known (hash, asset id, finished parts).
 */
export async function uploadFile(ctx: Context, job: Job): Promise<void> {
  const now = ctx.now ?? Date.now;
  try {
    if (!job.sha256) {
      ctx.report({ phase: "hashing", error: "" });
      job.sha256 = await sha256Hex(job.file);
      checkAborted(ctx);
    }
    ctx.report({ phase: "requesting", error: "" });
    let refreshes = 0;
    const cached = job.batch.instructions?.[job.index];
    let force = job.started === true || (cached !== undefined && expired(cached, now));
    job.started = true;
    let completeTries = 0;
    for (;;) {
      checkAborted(ctx);
      const instr = (await instructionsFor(ctx, job.batch, force))[job.index];
      force = true;
      if (instr) job.mediaId = instr.media_asset_id; // known even if cancelled just now
      checkAborted(ctx);
      if (!instr)
        throw new TransferFailed("The server did not return instructions for this file.", false);
      job.mediaId = instr.media_asset_id;
      ctx.report({ mediaId: instr.media_asset_id });

      if (instr.status === "pending" && instr.method !== null) {
        try {
          await transfer(ctx, job, instr, now);
        } catch (e) {
          if (e instanceof UrlsStale && refreshes < MAX_REFRESHES) {
            refreshes += 1;
            continue; // fresh URLs for the same asset, then only the parts not yet sent
          }
          if (e instanceof UrlsStale)
            throw new TransferFailed("The upload link keeps being refused.", true);
          throw e;
        }
      } else if (instr.status === "pending") {
        throw new Closed("expired"); // the upload window has closed
      } else if (instr.status !== "uploaded") {
        throw new Closed(
          instr.status === "cancelled"
            ? "cancelled"
            : instr.status === "rejected"
              ? "failed"
              : "expired",
        );
      }

      let media: Media;
      try {
        media = await complete(ctx, job, instr.media_asset_id);
      } catch (e) {
        if (isApiError(e) && e.code === "upload_incomplete" && completeTries < 1) {
          completeTries += 1;
          job.completedParts.clear(); // storage disagrees with what was sent: send every part again
          continue;
        }
        throw e;
      }
      const phase = settle(ctx, media);
      if (phase === "failed" && media.status === "rejected") {
        throw new TransferFailed(rejectionMessage(media), false);
      }
      if (phase === "processing") {
        ctx.report({ phase: "processing", loaded: job.file.size });
        const finished = await watchProcessing(ctx, instr.media_asset_id);
        if (finished?.processing_status === "failed") {
          throw new TransferFailed("The file was stored but could not be processed.", false);
        }
        ctx.report({ phase: finished ? "ready" : "processing" });
        return;
      }
      if (phase === "failed")
        throw new TransferFailed("The file was stored but could not be processed.", false);
      ctx.report({ phase, loaded: job.file.size });
      return;
    }
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") return; // cancelled or left the page
    if (e instanceof Closed) {
      ctx.report({
        phase: e.phase,
        error:
          e.phase === "expired"
            ? "The upload window closed. Upload the file again."
            : e.phase === "cancelled"
              ? "Cancelled."
              : "The file was not accepted.",
        retriable: false,
      });
    } else if (e instanceof TransferFailed) {
      ctx.report({ phase: "failed", error: e.message, retriable: e.retriable });
    } else if (isApiError(e)) {
      if (e.status === 409 && e.code === "upload_closed") {
        ctx.report({
          phase: "expired",
          error: "This upload is closed. Upload the file again.",
          retriable: false,
        });
      } else {
        ctx.report({ phase: "failed", error: e.message, retriable: e.status >= 500 });
      }
    } else if (e instanceof TypeError) {
      ctx.report({
        phase: "failed",
        error: "The connection was interrupted. Retry when you are back online.",
        retriable: true,
      });
    } else {
      ctx.report({ phase: "failed", error: "Something went wrong.", retriable: false });
    }
  }
}

/** Ask the server to cancel a pending upload. Safe to repeat. */
export function abortAsset(orgId: string, mediaId: string) {
  return unwrap(
    api.POST("/api/v1/orgs/{org_id}/media/{media_id}/abort", {
      params: { path: { org_id: orgId, media_id: mediaId } },
    }),
  );
}
