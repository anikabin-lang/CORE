import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createHash } from "node:crypto";
import { delay, http, HttpResponse } from "msw";

import { Providers } from "../../app/providers";
import { FakeBackend, membership, ORG_A, ORG_B } from "../../test/backend";
import { OpsBackend } from "../../test/ops";
import { renderApp } from "../../test/render";
import { server } from "../../test/server";
import { OrgContext } from "../organizations/OrgContext";

import { MediaSection } from "./MediaSection";
import {
  createXhrTransport,
  incrementalSha256Hex,
  xhrTransport,
  type PutRequest,
  type Target,
  type Transport,
} from "./uploader";

const sha = (bytes: Uint8Array) => createHash("sha256").update(bytes).digest("hex");
const bytesOf = (n: number) => Uint8Array.from({ length: n }, (_, i) => (i * 7) % 251);
const file = (name: string, size: number, type = "image/jpeg") =>
  new File([bytesOf(size)], name, { type });

interface Sent {
  url: string;
  headers: Record<string, string>;
  size: number;
  bytes: Uint8Array;
}

/** A stand-in for storage: records every signed PUT and answers with the scripted statuses. */
function fakeStorage(
  script: (n: number, req: PutRequest) => number | Promise<number> | "network" = () => 200,
) {
  const sent: Sent[] = [];
  const transport: Transport = async (req) => {
    const n = sent.length;
    sent.push({
      url: req.url,
      headers: req.headers,
      size: req.body.size,
      bytes: new Uint8Array(await req.body.arrayBuffer()),
    });
    req.onProgress(Math.floor(req.body.size / 2));
    req.onProgress(req.body.size);
    // like a real request, a cancelled transfer ends
    const aborted = new Promise<never>((_, reject) =>
      req.signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError"))),
    );
    const result = await Promise.race([Promise.resolve(script(n, req)), aborted]);
    if (result === "network") throw new TypeError("network");
    return result;
  };
  return { sent, transport };
}

function boot(build: (ops: OpsBackend) => Target, transport: Transport) {
  const backend = new FakeBackend({ memberships: [membership(ORG_A, "Alpha", "operator")] });
  const ops = new OpsBackend(backend);
  server.use(...backend.handlers(), ...ops.handlers());
  ops.multipartAbove = 8;
  ops.partSize = 4;
  const target = build(ops);
  const m = backend.memberships[0]!;
  render(
    <Providers retryDelay={0}>
      <OrgContext
        value={{
          orgId: ORG_A,
          membership: m,
          organization: {
            id: ORG_A,
            name: "Alpha",
            slug: "alpha",
            kind: "recovery_facility",
            created_at: "2026-12-01T09:00:00Z",
          },
          me: backend.me,
        }}
      >
        <MediaSection
          title="Photographs"
          target={target}
          canUpload
          transport={transport}
          pollMs={0}
        />
      </OrgContext>
    </Providers>,
  );
  return { ops };
}

const openInspection = (ops: OpsBackend): Target => ({
  inspectionId: ops.add(ORG_A, "inspections", {
    context: "incoming_load",
    survey_id: null,
    load_id: "loa-1",
    status: "open",
  }).id,
});
const choose = (...files: File[]) =>
  userEvent.upload(screen.getByLabelText("Choose files to upload"), files);
const intents = (ops: OpsBackend) => ops.calls.filter((c) => c.endsWith("/media/upload-intents"));
const media = (ops: OpsBackend) => ops.store(ORG_A).media;

describe("upload", () => {
  it("sends an Idempotency-Key and the signed headers, verifies the checksum and shows ready", async () => {
    const storage = fakeStorage();
    const keys: (string | null)[] = [];
    const bodies: Record<string, unknown>[] = [];
    const completed: unknown[] = [];
    const { ops } = boot(openInspection, storage.transport);
    ops.completeResult = (m) => {
      Object.assign(m, {
        status: "uploaded",
        verified_at: "2026-12-03T09:00:00Z",
        processing_status: "queued",
      });
      setTimeout(() => (m["processing_status"] = "succeeded"), 30);
      return m;
    };
    server.events.on("request:start", async ({ request }) => {
      const url = new URL(request.url);
      if (url.pathname.endsWith("/upload-intents")) {
        keys.push(request.headers.get("idempotency-key"));
        bodies.push((await request.clone().json()) as Record<string, unknown>);
      }
      if (url.pathname.endsWith("/complete")) completed.push(await request.clone().json());
    });
    const photo = file("wall.jpg", 6);
    await choose(photo);

    expect(await screen.findByText("Ready", { selector: "li *" })).toBeInTheDocument();
    expect(keys).toHaveLength(1);
    expect(keys[0]).toMatch(/^[0-9a-f]{32}$/);
    expect(bodies[0]).toMatchObject({
      files: [{ content_type: "image/jpeg", byte_size: 6, filename: "wall.jpg" }],
    });
    expect(storage.sent).toHaveLength(1);
    // exactly the signed headers: no CSRF token, no cookies, no extras
    expect(storage.sent[0]!.headers).toEqual({
      "Content-Type": "image/jpeg",
      "If-None-Match": "*",
    });
    expect(storage.sent[0]!.bytes).toEqual(bytesOf(6)); // the original, byte for byte
    expect(completed).toEqual([{ sha256: sha(bytesOf(6)) }]);
    // the page never shows the signed URL
    expect(document.body.innerHTML).not.toContain("storage.test");
  });

  it("shows progress while uploading", async () => {
    let release!: (n: number) => void;
    const storage = fakeStorage(() => new Promise<number>((r) => (release = r)));
    boot(openInspection, storage.transport);
    await choose(file("a.jpg", 6));
    const bar = await screen.findByRole("progressbar", { name: "Upload progress for a.jpg" });
    expect(bar).toHaveAttribute("max", "6");
    await waitFor(() => expect(bar).toHaveAttribute("value", "6"));
    expect(screen.getByText("Uploading")).toBeInTheDocument();
    release(200);
    expect(await screen.findByText("Verifying")).toBeInTheDocument();
  });

  it("uploads a multipart file in exact parts, in order, without ETags", async () => {
    const storage = fakeStorage();
    const { ops } = boot(openInspection, storage.transport);
    await choose(file("big.png", 10, "image/png"));
    await waitFor(() => expect(storage.sent).toHaveLength(3));
    expect(storage.sent.map((p) => p.size)).toEqual([4, 4, 2]); // the signed length of each part
    const joined = Uint8Array.from(storage.sent.flatMap((p) => Array.from(p.bytes)));
    expect(joined).toEqual(bytesOf(10));
    expect(
      storage.sent.every((p) => !("ETag" in p.headers) && !("If-None-Match" in p.headers)),
    ).toBe(true);
    await waitFor(() => expect(media(ops)[0]!["status"]).toBe("uploaded"));
  });

  it("refreshes expired instructions with the same key and body, without a second asset", async () => {
    const storage = fakeStorage((n) => (n === 0 ? 403 : 200));
    const { ops } = boot(openInspection, storage.transport);
    await choose(file("a.jpg", 6));
    await waitFor(() => expect(media(ops)[0]!["status"]).toBe("uploaded"));
    expect(storage.sent).toHaveLength(2); // refused once, then the refreshed link worked
    expect(intents(ops)).toHaveLength(2); // created, then replayed
    expect(media(ops)).toHaveLength(1); // the replay did not create another asset
    expect(ops.intents.size).toBe(1); // one key throughout
  });

  it("only re-sends the parts that were not finished after a refresh", async () => {
    const storage = fakeStorage((n) => (n === 1 ? 403 : 200)); // part 2 is refused once
    const { ops } = boot(openInspection, storage.transport);
    await choose(file("big.png", 10, "image/png"));
    await waitFor(() => expect(media(ops)[0]!["status"]).toBe("uploaded"));
    expect(storage.sent.map((p) => p.size)).toEqual([4, 4, 4, 2]); // part 1 was not sent twice
    expect(media(ops)).toHaveLength(1);
  });

  it("retries after a lost connection through a replay, never a new asset", async () => {
    const storage = fakeStorage((n) => (n === 0 ? "network" : 200));
    const { ops } = boot(openInspection, storage.transport);
    await choose(file("a.jpg", 6));
    expect(await screen.findByText(/connection was interrupted/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry a.jpg" }));
    await waitFor(() => expect(media(ops)[0]!["status"]).toBe("uploaded"));
    expect(media(ops)).toHaveLength(1);
    expect(intents(ops)).toHaveLength(2);
  });

  it("treats 412 on a retried PUT as 'already stored' and goes on to verify", async () => {
    const storage = fakeStorage((n) => (n === 0 ? "network" : 412));
    const { ops } = boot(openInspection, storage.transport);
    await choose(file("a.jpg", 6));
    await userEvent.click(await screen.findByRole("button", { name: "Retry a.jpg" }));
    await waitFor(() => expect(media(ops)[0]!["status"]).toBe("uploaded"));
  });

  it("shows why the server rejected a file and offers no retry", async () => {
    const storage = fakeStorage();
    const { ops } = boot(openInspection, storage.transport);
    ops.completeResult = (m) => {
      Object.assign(m, { status: "rejected", rejection_code: "checksum_mismatch" });
      return m;
    };
    await choose(file("a.jpg", 6));
    expect(
      await screen.findByText(/changed during upload \(checksum mismatch\)/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retry a.jpg" })).not.toBeInTheDocument();
  });

  it("shows expired when the upload window has closed, and does not retry", async () => {
    const storage = fakeStorage();
    const { ops } = boot(openInspection, storage.transport);
    ops.closeAll = true;
    await choose(file("a.jpg", 6));
    expect(
      await screen.findByText("The upload window closed. Upload the file again."),
    ).toBeInTheDocument();
    expect(screen.getByText("Expired", { selector: "li span" })).toBeInTheDocument();
    expect(storage.sent).toHaveLength(0);
    expect(screen.queryByRole("button", { name: "Retry a.jpg" })).not.toBeInTheDocument();
    // uploading again is an explicit new request with a new key
    ops.closeAll = false;
    await choose(file("a.jpg", 6));
    await waitFor(() => expect(storage.sent).toHaveLength(1));
    expect(ops.intents.size).toBe(2);
  });

  it("cancels a transfer and tells the server", async () => {
    const storage = fakeStorage(() => new Promise<number>(() => undefined)); // never finishes
    const { ops } = boot(openInspection, storage.transport);
    await choose(file("a.jpg", 6));
    await screen.findByRole("progressbar");
    await userEvent.click(screen.getByRole("button", { name: "Cancel a.jpg" }));
    await waitFor(() => expect(media(ops)[0]!["status"]).toBe("cancelled"));
    expect(ops.calls.some((c) => c.endsWith("/abort"))).toBe(true);
    expect(screen.getAllByText("Cancelled").length).toBeGreaterThan(0);
  });

  it("keeps a file cancelled while the intent is in flight cancelled, and still tells the server", async () => {
    const storage = fakeStorage();
    const { ops } = boot(openInspection, storage.transport);
    server.use(
      http.post("*/api/v1/orgs/:orgId/media/upload-intents", async () => {
        await delay(120);
        return undefined; // then the normal handler answers
      }),
    );
    await choose(file("a.jpg", 6));
    await userEvent.click(await screen.findByRole("button", { name: "Cancel a.jpg" }));
    await waitFor(() => expect(media(ops)[0]?.["status"]).toBe("cancelled"));
    expect(ops.calls.some((c) => c.endsWith("/abort"))).toBe(true);
    expect(storage.sent).toHaveLength(0);
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
    expect(screen.getByText("Cancelled", { selector: "li span" })).toBeInTheDocument();
  });

  it("refuses unsupported or empty files before asking the server for anything", async () => {
    const storage = fakeStorage();
    const { ops } = boot(openInspection, storage.transport);
    const input = screen.getByLabelText("Choose files to upload");
    // userEvent filters by `accept`; fire the change directly to exercise the check
    await userEvent.upload(
      input,
      [
        file("archive.zip", 6, "application/zip"),
        file("note.pdf", 6, "application/pdf"),
        file("empty.jpg", 0),
      ],
      { applyAccept: false },
    );
    const alert = await screen.findByRole("alert");
    expect(
      within(alert).getByText(/archive.zip: this file type cannot be attached here/),
    ).toBeInTheDocument();
    expect(within(alert).getByText(/note.pdf/)).toBeInTheDocument(); // documents go on loads, not inspections
    expect(within(alert).getByText(/empty.jpg: the file is empty/)).toBeInTheDocument();
    expect(intents(ops)).toHaveLength(0);
  });

  it("uploads an MP4 video through multipart/single flow and computes streaming SHA-256 across chunks", async () => {
    // Streaming SHA-256 across chunk boundaries must match Node's native digest.
    const big = bytesOf(500_000);
    const streamDigest = await incrementalSha256Hex(new Blob([big]), undefined, 64 * 1024);
    expect(streamDigest).toBe(sha(big));

    const storage = fakeStorage();
    const { ops } = boot(openInspection, storage.transport);
    ops.completeResult = (m) => {
      Object.assign(m, {
        status: "uploaded",
        verified_at: "2026-12-03T09:00:00Z",
        processing_status: "queued",
      });
      setTimeout(
        () =>
          Object.assign(m, {
            processing_status: "succeeded",
            duration_ms: 4500,
            frame_count: 3,
          }),
        30,
      );
      return m;
    };

    const clip = file("walkthrough.mp4", 10, "video/mp4");
    await choose(clip);

    expect(
      await screen.findByText("Ready", { selector: "li *" }, { timeout: 3000 }),
    ).toBeInTheDocument();
    expect(await screen.findByText(/3 extracted frames ready for AI analysis/)).toBeInTheDocument();
    expect(media(ops)[0]).toMatchObject({ kind: "video", content_type: "video/mp4" });
  });

  it("exposes photo/video accept attributes and handles mixed JPEG + MOV multi-file uploads", async () => {
    const storage = fakeStorage();
    const { ops } = boot(openInspection, storage.transport);

    const input = screen.getByLabelText<HTMLInputElement>("Choose files to upload");
    expect(input).toHaveAttribute("multiple");
    const acceptAttr = input.getAttribute("accept") ?? "";
    for (const token of [
      "image/jpeg",
      "image/png",
      "image/webp",
      "image/heic",
      "video/mp4",
      "video/quicktime",
      ".mp4",
      ".mov",
    ]) {
      expect(acceptAttr).toContain(token);
    }
    expect(screen.getByRole("button", { name: "Add photos or videos" })).toBeInTheDocument();
    expect(screen.getByText(/JPEG, PNG, WebP, HEIC/)).toBeInTheDocument();
    expect(screen.getByText(/MP4, MOV/)).toBeInTheDocument();

    ops.completeResult = (m) => {
      Object.assign(m, {
        status: "uploaded",
        verified_at: "2026-12-03T09:00:00Z",
        processing_status: m["kind"] === "video" ? "queued" : "succeeded",
      });
      if (m["kind"] === "video") {
        setTimeout(
          () =>
            Object.assign(m, {
              processing_status: "succeeded",
              duration_ms: 4000,
              frame_count: 2,
            }),
          30,
        );
      }
      return m;
    };

    await userEvent.upload(input, [
      file("site.jpg", 6, "image/jpeg"),
      new File([bytesOf(10)], "walk.MOV", { type: "" }),
    ]);

    expect(
      await screen.findByText(/2 extracted frames ready for AI analysis/, {}, { timeout: 3000 }),
    ).toBeInTheDocument();
    expect(media(ops)).toHaveLength(2);
    expect(media(ops).map((m) => m["content_type"])).toEqual(["image/jpeg", "video/quicktime"]);
  });

  it("rejects videos over 500 MB before creating upload intents", async () => {
    const storage = fakeStorage();
    const { ops } = boot(openInspection, storage.transport);
    const huge = {
      name: "huge.mov",
      type: "video/quicktime",
      size: 500 * 1024 * 1024 + 1,
    } as unknown as File;
    const input = screen.getByLabelText("Choose files to upload");
    await userEvent.upload(input, huge, { applyAccept: false });
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText(/huge\.mov: larger than 500 MB/)).toBeInTheDocument();
    expect(intents(ops)).toHaveLength(0);
  });

  it("accepts a HEIC photo whose browser type is empty, using the extension", async () => {
    const storage = fakeStorage();
    const { ops } = boot(openInspection, storage.transport);
    await userEvent.upload(
      screen.getByLabelText("Choose files to upload"),
      new File([bytesOf(6)], "IMG_1.HEIC", { type: "" }),
      { applyAccept: false },
    );
    await waitFor(() => expect(media(ops)).toHaveLength(1));
    expect(media(ops)[0]!["content_type"]).toBe("image/heic");
  });

  it("attaches documents to a load, not photographs", async () => {
    const storage = fakeStorage();
    const { ops } = boot(
      (o) => ({ loadId: o.add(ORG_A, "loads", { status: "received" }).id }),
      storage.transport,
    );
    await choose(file("ticket.pdf", 6, "application/pdf"));
    await waitFor(() => expect(media(ops)).toHaveLength(1));
    expect(media(ops)[0]).toMatchObject({ kind: "document", content_type: "application/pdf" });
    expect(screen.getByRole("button", { name: "Add documents" })).toBeInTheDocument();
  });

  it("shows the server's conflict when the inspection was closed meanwhile", async () => {
    const storage = fakeStorage();
    const { ops } = boot((o) => {
      const t = openInspection(o);
      return t;
    }, storage.transport);
    ops.stores.get(ORG_A)!.inspections[0]!["status"] = "completed";
    await choose(file("a.jpg", 6));
    expect(
      await screen.findByText("A completed inspection accepts no new media.", { selector: "li p" }),
    ).toBeInTheDocument();
    expect(storage.sent).toHaveLength(0);
  });
});

describe("upload and organisation switching", () => {
  it("aborts an organisation's transfers when the person switches, and keeps its files out of the other", async () => {
    const backend = new FakeBackend({
      memberships: [
        membership(ORG_A, "Alpha", "org_admin"),
        membership(ORG_B, "Beta", "org_admin"),
      ],
    });
    const ops = new OpsBackend(backend);
    ops.multipartAbove = 1_000_000;
    server.use(...ops.handlers());
    const insp = ops.add(ORG_A, "inspections", {
      context: "incoming_load",
      survey_id: null,
      load_id: "loa-1",
      status: "open",
    });
    let aborted = false;
    let started = false;
    const cors = {
      "access-control-allow-origin": "*",
      "access-control-allow-headers": "*",
      "access-control-allow-methods": "PUT",
    };
    server.use(
      http.options(
        "https://storage.test/*",
        () => new HttpResponse(null, { status: 204, headers: cors }),
      ),
      http.put("https://storage.test/*", async ({ request }) => {
        started = true;
        request.signal.addEventListener("abort", () => (aborted = true));
        await delay("infinite");
        return new HttpResponse(null, { status: 200, headers: cors });
      }),
    );
    renderApp(backend, `/orgs/${ORG_A}/inspections/${insp.id}`);
    const input = await screen.findByLabelText("Choose files to upload");
    await userEvent.upload(input, file("a.jpg", 6));
    await waitFor(() => expect(started).toBe(true));
    const completesBefore = ops.calls.filter((c) => c.endsWith("/complete")).length;

    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Organisation" }), ORG_B);
    await screen.findByRole("heading", { name: "Inspections" });
    await waitFor(() => expect(aborted).toBe(true));
    expect(screen.queryByText("a.jpg")).not.toBeInTheDocument();
    expect(ops.calls.filter((c) => c.endsWith("/complete")).length).toBe(completesBefore);
    expect(ops.store(ORG_B).media).toHaveLength(0);
    expect(document.body.innerHTML).not.toContain("storage.test");
  });
});

describe("the browser transport", () => {
  it("gives up on a stalled transfer as a lost connection, so retry appears and the queue moves on", async () => {
    const cors = {
      "access-control-allow-origin": "*",
      "access-control-allow-headers": "*",
      "access-control-allow-methods": "PUT",
    };
    server.use(
      http.options(
        "https://storage.test/*",
        () => new HttpResponse(null, { status: 204, headers: cors }),
      ),
      http.put("https://storage.test/*", async () => {
        await delay("infinite");
        return new HttpResponse(null, { status: 200, headers: cors });
      }),
    );
    await expect(
      createXhrTransport(50)({
        url: "https://storage.test/m-1",
        headers: {},
        body: new Blob([bytesOf(6)]),
        signal: new AbortController().signal,
        onProgress: () => undefined,
      }),
    ).rejects.toBeInstanceOf(TypeError);
  });

  it("sends only the signed headers straight to storage, with no CSRF token and no credentials", async () => {
    let seen: Request | undefined;
    const cors = {
      "access-control-allow-origin": "*",
      "access-control-allow-headers": "*",
      "access-control-allow-methods": "PUT",
    };
    server.use(
      http.options(
        "https://storage.test/*",
        () => new HttpResponse(null, { status: 204, headers: cors }),
      ),
      http.put("https://storage.test/*", ({ request }) => {
        seen = request;
        return new HttpResponse(null, { status: 200, headers: cors });
      }),
    );
    const progress: number[] = [];
    const status = await xhrTransport({
      url: "https://storage.test/m-1",
      headers: { "Content-Type": "image/jpeg", "If-None-Match": "*" },
      body: new Blob([bytesOf(6)]),
      signal: new AbortController().signal,
      onProgress: (n) => progress.push(n),
    });
    expect(status).toBe(200);
    expect(seen?.headers.get("content-type")).toBe("image/jpeg");
    expect(seen?.headers.get("if-none-match")).toBe("*");
    expect(seen?.headers.get("x-csrf-token")).toBeNull();
    expect(seen?.headers.get("cookie")).toBeNull();
    expect(seen?.credentials).not.toBe("include");
  });
});
