import { api, unwrap } from "../../api/client";
import { isApiError } from "../../api/problem";
import type { components } from "../../api/schema";
import type { Media, UploadInstructions } from "../../api/types";
import { tStandalone, type TranslationKey } from "../../i18n/I18nProvider";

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
  kind?: "image" | "video" | "document";
  size: number;
  phase: Phase;
  loaded: number;
  previewUrl?: string;
  durationSec?: number;
  frameCount?: number;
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
/** Hash large videos in 4 MiB slices to bound browser RAM (never load 500 MB at once). */
const HASH_CHUNK_BYTES = 4 * 1024 * 1024;
const SMALL_CRYPTO_THRESHOLD_BYTES = 8 * 1024 * 1024;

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
  /** Milliseconds between checks while the server processes an image or video. */
  pollMs: number;
  now?: () => number;
}

const MAX_REFRESHES = 2;
const MAX_POLLS = 90;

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
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

// Standard FIPS 180-4 SHA-256 initial hash values and round constants.
const K256 = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]);

class StreamingSha256 {
  private readonly h = new Uint32Array([
    0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
  ]);
  private readonly block = new Uint8Array(64);
  private readonly w = new Uint32Array(64);
  private blockLen = 0;
  private bytesHashed = 0;

  update(chunk: Uint8Array) {
    this.bytesHashed += chunk.length;
    let offset = 0;
    if (this.blockLen > 0) {
      const take = Math.min(64 - this.blockLen, chunk.length);
      this.block.set(chunk.subarray(0, take), this.blockLen);
      this.blockLen += take;
      offset += take;
      if (this.blockLen === 64) {
        this.compress(this.block, 0);
        this.blockLen = 0;
      }
    }
    while (offset + 64 <= chunk.length) {
      this.compress(chunk, offset);
      offset += 64;
    }
    if (offset < chunk.length) {
      this.block.set(chunk.subarray(offset), 0);
      this.blockLen = chunk.length - offset;
    }
  }

  digestHex(): string {
    const bitLenHi = Math.floor((this.bytesHashed * 8) / 0x100000000);
    const bitLenLo = (this.bytesHashed * 8) >>> 0;
    this.block[this.blockLen++] = 0x80;
    if (this.blockLen > 56) {
      this.block.fill(0, this.blockLen, 64);
      this.compress(this.block, 0);
      this.blockLen = 0;
    }
    this.block.fill(0, this.blockLen, 56);
    const view = new DataView(this.block.buffer);
    view.setUint32(56, bitLenHi, false);
    view.setUint32(60, bitLenLo, false);
    this.compress(this.block, 0);
    return Array.from(this.h, (val) => val.toString(16).padStart(8, "0")).join("");
  }

  private compress(buf: Uint8Array, pos: number) {
    const w = this.w;
    for (let i = 0; i < 16; i++) {
      const j = pos + i * 4;
      w[i] = ((buf[j]! << 24) | (buf[j + 1]! << 16) | (buf[j + 2]! << 8) | buf[j + 3]!) >>> 0;
    }
    for (let i = 16; i < 64; i++) {
      const s0 =
        ((w[i - 15]! >>> 7) | (w[i - 15]! << 25)) ^
        ((w[i - 15]! >>> 18) | (w[i - 15]! << 14)) ^
        (w[i - 15]! >>> 3);
      const s1 =
        ((w[i - 2]! >>> 17) | (w[i - 2]! << 15)) ^
        ((w[i - 2]! >>> 19) | (w[i - 2]! << 13)) ^
        (w[i - 2]! >>> 10);
      w[i] = (w[i - 16]! + s0 + w[i - 7]! + s1) >>> 0;
    }
    let [a, b, c, d, e, f, g, h] = this.h as unknown as [
      number,
      number,
      number,
      number,
      number,
      number,
      number,
      number,
    ];
    for (let i = 0; i < 64; i++) {
      const S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
      const ch = (e & f) ^ (~e & g);
      const temp1 = (h + S1 + ch + K256[i]! + w[i]!) >>> 0;
      const S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const temp2 = (S0 + maj) >>> 0;
      h = g;
      g = f;
      f = e;
      e = (d + temp1) >>> 0;
      d = c;
      c = b;
      b = a;
      a = (temp1 + temp2) >>> 0;
    }
    this.h[0] = (this.h[0]! + a) >>> 0;
    this.h[1] = (this.h[1]! + b) >>> 0;
    this.h[2] = (this.h[2]! + c) >>> 0;
    this.h[3] = (this.h[3]! + d) >>> 0;
    this.h[4] = (this.h[4]! + e) >>> 0;
    this.h[5] = (this.h[5]! + f) >>> 0;
    this.h[6] = (this.h[6]! + g) >>> 0;
    this.h[7] = (this.h[7]! + h) >>> 0;
  }
}

/** Hash a blob in 4 MiB slices so multi-hundred-MB videos stay under ~8 MB of RAM. */
export async function incrementalSha256Hex(
  file: Blob,
  signal?: AbortSignal,
  chunkSize = HASH_CHUNK_BYTES,
): Promise<string> {
  const hasher = new StreamingSha256();
  for (let offset = 0; offset < file.size; offset += chunkSize) {
    if (signal?.aborted) throw new DOMException("aborted", "AbortError");
    const slice = file.slice(offset, Math.min(file.size, offset + chunkSize));
    const buf = await slice.arrayBuffer();
    hasher.update(new Uint8Array(buf));
  }
  return hasher.digestHex();
}

export async function sha256Hex(file: Blob, signal?: AbortSignal): Promise<string> {
  if (file.size <= SMALL_CRYPTO_THRESHOLD_BYTES && globalThis.crypto?.subtle) {
    const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
    return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
  }
  return incrementalSha256Hex(file, signal);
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
    if ((status >= 200 && status < 300) || status === 412) return;
    if (status === 403) throw new UrlsStale();
    throw new TransferFailed(tStandalone("media.errors.storageRefusedUpload", { status }), true);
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
          body: file.slice(start, start + part.byte_size),
        },
        (loaded) => ctx.report({ loaded: done + loaded }),
      );
      if (status === 403) throw new UrlsStale();
      if (status < 200 || status >= 300) {
        throw new TransferFailed(
          tStandalone("media.errors.storageRefusedPart", { part: part.part_number, status }),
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

const REJECTED_KEYS: Record<string, TranslationKey> = {
  size_mismatch: "media.errors.sizeMismatch",
  type_mismatch: "media.errors.typeMismatch",
  checksum_mismatch: "media.errors.checksumMismatch",
  content_mismatch: "media.errors.contentMismatch",
  video_too_long: "media.errors.videoTooLong",
  video_unreadable: "media.errors.videoUnreadable",
  video_empty: "media.errors.videoEmpty",
  video_missing_inspection: "media.errors.videoMissingInspection",
};

function rejectionMessage(media: Media): string {
  const code = media.rejection_code ?? media.processing_error_code;
  const key = code ? REJECTED_KEYS[code] : undefined;
  if (key) return tStandalone(key);
  return code
    ? tStandalone("media.errors.notAcceptedCode", { code: code.replaceAll("_", " ") })
    : tStandalone("media.errors.notAccepted");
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
      job.sha256 = await sha256Hex(job.file, ctx.signal);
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
      if (instr) job.mediaId = instr.media_asset_id;
      checkAborted(ctx);
      if (!instr) throw new TransferFailed(tStandalone("media.errors.noInstructions"), false);
      job.mediaId = instr.media_asset_id;
      ctx.report({ mediaId: instr.media_asset_id });

      if (instr.status === "pending" && instr.method !== null) {
        try {
          await transfer(ctx, job, instr, now);
        } catch (e) {
          if (e instanceof UrlsStale && refreshes < MAX_REFRESHES) {
            refreshes += 1;
            continue;
          }
          if (e instanceof UrlsStale)
            throw new TransferFailed(tStandalone("media.errors.linksRefused"), true);
          throw e;
        }
      } else if (instr.status === "pending") {
        throw new Closed("expired");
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
          job.completedParts.clear();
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
          throw new TransferFailed(rejectionMessage(finished), false);
        }
        ctx.report({
          phase: finished ? "ready" : "processing",
          ...(finished?.duration_ms ? { durationSec: finished.duration_ms / 1000 } : {}),
          ...(finished?.frame_count !== null && finished?.frame_count !== undefined
            ? { frameCount: finished.frame_count }
            : {}),
        });
        return;
      }
      if (phase === "failed") {
        throw new TransferFailed(rejectionMessage(media), false);
      }
      ctx.report({ phase, loaded: job.file.size });
      return;
    }
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") return;
    if (e instanceof Closed) {
      ctx.report({
        phase: e.phase,
        error:
          e.phase === "expired"
            ? tStandalone("media.errors.windowClosed")
            : e.phase === "cancelled"
              ? tStandalone("media.errors.cancelled")
              : tStandalone("media.errors.notAccepted"),
        retriable: false,
      });
    } else if (e instanceof TransferFailed) {
      ctx.report({ phase: "failed", error: e.message, retriable: e.retriable });
    } else if (isApiError(e)) {
      if (e.status === 409 && e.code === "upload_closed") {
        ctx.report({
          phase: "expired",
          error: tStandalone("media.errors.alreadyClosed"),
          retriable: false,
        });
      } else {
        ctx.report({ phase: "failed", error: e.message, retriable: e.status >= 500 });
      }
    } else if (e instanceof TypeError) {
      ctx.report({
        phase: "failed",
        error: tStandalone("media.errors.connectionInterrupted"),
        retriable: true,
      });
    } else {
      ctx.report({
        phase: "failed",
        error: tStandalone("media.errors.somethingWentWrong"),
        retriable: false,
      });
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
