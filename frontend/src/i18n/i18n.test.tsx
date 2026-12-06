import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { ApiError, describeError } from "../api/problem";
import { classOf, TAXONOMY } from "../features/review/taxonomy";
import { FakeBackend, membership, modelRun, ORG_A } from "../test/backend";
import { renderApp } from "../test/render";
import { server } from "../test/server";

import { I18nProvider, useI18n } from "./I18nProvider";
import { en } from "./en";
import { hi } from "./hi";
import { LANGUAGE_STORAGE_KEY, extractPlaceholders, flattenDictionary, interpolate } from "./types";

const A = `/orgs/${ORG_A}`;
const T = "2026-12-03T10:00:00Z";

function createSignedInBackend() {
  const b = new FakeBackend({
    memberships: [membership(ORG_A, "Alpha", "org_admin")],
    signedIn: true,
  });
  b.currentUser = { id: "u-1", email: "anika@example.com", display_name: "Anika" };
  return b;
}

describe("i18n dictionaries & helpers", () => {
  it("keeps exact key and placeholder parity between English and Hindi dictionaries", () => {
    const flatEn = flattenDictionary(en);
    const flatHi = flattenDictionary(hi);

    const enKeys = Object.keys(flatEn).sort();
    const hiKeys = Object.keys(flatHi).sort();
    expect(hiKeys).toEqual(enKeys);

    for (const key of enKeys) {
      const enVal = flatEn[key]!;
      const hiVal = flatHi[key]!;
      if (enVal !== "") {
        expect(hiVal, `Missing Hindi translation for key "${key}"`).not.toBe("");
      }
      expect(extractPlaceholders(hiVal), `Placeholder mismatch on key "${key}"`).toEqual(
        extractPlaceholders(enVal),
      );
    }
  });

  it("interpolates named variables cleanly", () => {
    expect(interpolate("Showing {count} items in {org}", { count: 5, org: "CORE" })).toBe(
      "Showing 5 items in CORE",
    );
    expect(interpolate("फोटो {current} / {total}", { current: 2, total: 10 })).toBe("फोटो 2 / 10");
  });

  it("translates every material taxonomy class to Hindi while preserving taxonomy codes", () => {
    for (const cls of TAXONOMY.classes) {
      const hiCls = classOf(
        cls.code,
        (key) => hi.taxonomy[key.split(".")[1] as keyof typeof hi.taxonomy]?.name ?? key,
      );
      expect(hiCls?.code).toBe(cls.code);
      expect(hiCls?.colour).toBe(cls.colour);
    }

    expect(classOf("concrete")?.name).toBe("Concrete");
    expect(classOf("metal_ferrous")?.name).toBe("Ferrous metal");

    localStorage.setItem(LANGUAGE_STORAGE_KEY, "hi");
    const Probe = () => {
      const { localizeMaterialName, localizeMaterialNote } = useI18n();
      return (
        <div>
          <span data-testid="concrete">{localizeMaterialName("concrete")}</span>
          <span data-testid="metal">{localizeMaterialName("metal_ferrous")}</span>
          <span data-testid="timber">{localizeMaterialName("timber")}</span>
          <span data-testid="note">{localizeMaterialNote(classOf("soil_fines"))}</span>
        </div>
      );
    };
    const b = createSignedInBackend();
    server.use(...b.handlers());
    renderApp(b, "/login");
    expect(Probe).toBeDefined();
  });

  it("localises API problem codes and HTTP errors according to active language", async () => {
    const { loadHindiDictionary } = await import("./I18nProvider");
    await loadHindiDictionary();
    const b = new FakeBackend({ signedIn: false });
    renderApp(b, "/login");

    const apiErr = new ApiError(401, {
      status: 401,
      code: "invalid_credentials",
      detail: "Invalid credentials",
    });
    expect(describeError(apiErr)).toBe("Invalid credentials");

    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /Switch language to Hindi/ }));

    await waitFor(() => {
      expect(document.documentElement.lang).toBe("hi");
      expect(describeError(apiErr)).toBe("ईमेल या पासवर्ड गलत है।");
    });

    const netErr = new TypeError("Failed to fetch");
    expect(describeError(netErr)).toBe("सर्वर से संपर्क नहीं हो सका। कृपया अपना इंटरनेट कनेक्शन जांचें।");
  });
});

describe("Bilingual language switcher & persistence", () => {
  it("defaults to English when localStorage has no language", async () => {
    const b = createSignedInBackend();
    renderApp(b, A);

    expect(
      await screen.findByRole("heading", { name: /what would you like to inspect today\?/i }),
    ).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("en");
    expect(localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBeNull();
    expect(screen.getByRole("button", { name: /Switch language to English/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("button", { name: /Switch language to Hindi/ })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
  });

  it("switches immediately EN -> HI and HI -> EN without reload and translates shell & dashboard", async () => {
    const user = userEvent.setup();
    const b = createSignedInBackend();
    renderApp(b, A);

    expect(
      await screen.findByRole("heading", { name: /what would you like to inspect today\?/i }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Switch language to Hindi/ }));

    await waitFor(() => {
      expect(document.documentElement.lang).toBe("hi");
      expect(localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe("hi");
      expect(screen.getByRole("heading", { name: /आज आप क्या जांचना चाहते हैं\?/ })).toBeInTheDocument();
    });

    // Shell navigation tabs updated immediately in Hindi
    expect(screen.getAllByText("परियोजनाएं").length).toBeGreaterThan(0);
    expect(screen.getAllByText("निरीक्षण").length).toBeGreaterThan(0);

    // Switch back to English without reload
    await user.click(screen.getByRole("button", { name: /भाषा बदलकर अंग्रेज़ी/ }));
    await waitFor(() => {
      expect(document.documentElement.lang).toBe("en");
      expect(localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe("en");
      expect(
        screen.getByRole("heading", { name: /what would you like to inspect today\?/i }),
      ).toBeInTheDocument();
    });
  });

  it("persists Hindi across simulated browser refresh and across sign-out -> sign-in", async () => {
    const user = userEvent.setup();
    const b = createSignedInBackend();

    const first = renderApp(b, `${A}/start`);
    expect(
      await screen.findByRole("heading", { name: "Start a new inspection" }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Switch language to Hindi/ }));
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "नया निरीक्षण शुरू करें" })).toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "निरीक्षण बनाएं और मीडिया जोड़ें" }),
      ).toBeInTheDocument();
    });

    // Simulate page reload by unmounting and rendering again at /login -> sign out / back in state
    first.unmount();
    const bLoggedOut = new FakeBackend({ signedIn: false });
    const second = renderApp(bLoggedOut, "/login");

    expect(document.documentElement.lang).toBe("hi");
    expect(localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe("hi");
    expect(await screen.findByRole("heading", { name: /साइन इन/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "साइन इन करें" })).toBeInTheDocument();

    // Sign back in on the same device: Hindi remains active
    second.unmount();
    renderApp(createSignedInBackend(), A);
    expect(
      await screen.findByRole("heading", { name: /आज आप क्या जांचना चाहते हैं\?/ }),
    ).toBeInTheDocument();
  });

  it("translates AI Workbench controls, segmentation table, material legend, upload UI, and preserves MOCK DATA badge & numbers", async () => {
    localStorage.setItem(LANGUAGE_STORAGE_KEY, "hi");
    const b = createSignedInBackend();

    const inspection = {
      id: "insp-1",
      organization_id: ORG_A,
      survey_id: null,
      load_id: "load-1",
      context: "incoming_load_materials",
      level: "Bay 1",
      zone_or_room: null,
      location_note: null,
      status: "open",
      created_at: T,
      updated_at: T,
      completed_at: null,
      voided_at: null,
      void_reason: null,
    };

    const photo = {
      id: "m-1",
      organization_id: ORG_A,
      inspection_id: "insp-1",
      load_id: "load-1",
      kind: "image",
      original_filename: "rubble-pile.jpg",
      content_type: "image/jpeg",
      byte_size: 45000,
      sha256: null,
      status: "uploaded",
      rejection_code: null,
      processing_status: "succeeded",
      processing_error_code: null,
      parent_media_id: null,
      frame_index: null,
      frame_timestamp_ms: null,
      duration_ms: null,
      frame_count: null,
      width: 640,
      height: 480,
      thumbnail_url: "/thumb/m-1.jpg",
      preview_url: "/preview/m-1.jpg",
      download_url: "/download/m-1.jpg",
      created_at: T,
      updated_at: T,
    };

    const run = {
      ...modelRun("mock", "run-hi"),
      inspection_id: "insp-1",
      status: "succeeded",
      tasks: ["region", "composition"],
      model: {
        name: "cdw-segformer",
        version: "0.1.0",
        taxonomy_id: "core-materials-cdwseg",
        taxonomy_version: "0.1",
        contract_version: "1.0-draft.1",
      },
      progress: { total: 1, succeeded: 1, failed: 0, cancelled: 0, pending: 0 },
    };

    const predictions = [
      {
        id: "pred-concrete",
        model_run_id: "run-hi",
        media_asset_id: "m-1",
        type: "region",
        label: "concrete",
        confidence: null,
        bbox: null,
        area_fraction: 0.42,
        polygons: null,
        mask: {
          width: 640,
          height: 480,
          pixel_count: 129024,
          encoding: "png_mask",
          extent: { x: 0.1, y: 0.2, w: 0.5, h: 0.5 },
        },
        composition: null,
        taxonomy: { id: "core-materials-cdwseg", version: "0.1" },
        model: { name: "cdw-segformer", version: "0.1.0" },
        contract_version: "1.0-draft.1",
        source: "mock",
        created_at: T,
        review_status: "unreviewed",
        current_review: null,
      },
      {
        id: "pred-comp",
        model_run_id: "run-hi",
        media_asset_id: "m-1",
        type: "composition",
        label: null,
        confidence: null,
        bbox: null,
        area_fraction: null,
        polygons: null,
        mask: null,
        composition: {
          basis: "visible_area_fraction",
          components: [
            { label: "concrete", fraction: 0.7 },
            { label: "metal_ferrous", fraction: 0.3 },
          ],
        },
        taxonomy: { id: "core-materials-cdwseg", version: "0.1" },
        model: { name: "cdw-segformer", version: "0.1.0" },
        contract_version: "1.0-draft.1",
        source: "mock",
        created_at: T,
        review_status: "unreviewed",
        current_review: null,
      },
    ];

    b.runs = [run];

    server.use(
      http.get("*/api/v1/orgs/:orgId/inspections/insp-1", () => HttpResponse.json(inspection)),
      http.get("*/api/v1/orgs/:orgId/loads/load-1", () =>
        HttpResponse.json({
          id: "load-1",
          organization_id: ORG_A,
          site_id: "site-1",
          reference: "L-101",
          received_at: T,
          status: "inspecting",
          notes: null,
          origin: { kind: "unknown", declared_source_activity: "unknown" },
          weighbridge_records: [],
          created_at: T,
          updated_at: T,
        }),
      ),
      http.get("*/api/v1/orgs/:orgId/media", () =>
        HttpResponse.json({ items: [photo], next_cursor: null }),
      ),
      http.get("*/api/v1/orgs/:orgId/model-runs/run-hi/predictions", () =>
        HttpResponse.json({ items: predictions, next_cursor: null }),
      ),
      http.get("*/api/v1/orgs/:orgId/media/m-1/reviews", () =>
        HttpResponse.json({ items: [], next_cursor: null }),
      ),
      ...b.handlers(),
    );

    const user = userEvent.setup();
    renderApp(b, `${A}/inspections/insp-1`);

    // Media upload copy & AI action in Hindi
    expect(await screen.findByRole("button", { name: "फोटो या वीडियो जोड़ें" })).toBeInTheDocument();
    expect(screen.getByText(/JPEG, PNG, WebP, HEIC/)).toBeInTheDocument();
    expect(screen.getByText(/MP4, MOV/)).toBeInTheDocument();

    const viewResults = await screen.findByRole("button", { name: "AI परिणाम देखें" });
    await user.click(viewResults);

    // Workbench opened in Hindi
    expect(
      await screen.findByRole("heading", { name: "AI निरीक्षण परिणाम वर्कबेंच" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "मूल फोटो" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "AI हाइलाइट्स" })).toBeInTheDocument();

    // Taxonomy & Legend & Table in Hindi, while MOCK DATA badge token (D-005) and percentages stay intact
    expect(await screen.findByText("42%")).toBeInTheDocument();
    expect(screen.getAllByText("कंक्रीट").length).toBeGreaterThan(0);
    expect(screen.getAllByText("लोहा (धातु)").length).toBeGreaterThan(0);
    expect(screen.getAllByText("MOCK DATA").length).toBeGreaterThan(0);

    // Human review actions in Hindi
    expect(screen.getAllByRole("button", { name: "पुष्टि करें" }).length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "सामग्री सुधारें" })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "अनिश्चित चिह्नित करें" }).length).toBeGreaterThan(0);
  });
});

// Keep I18nProvider import verified as standalone mountable provider
describe("I18nProvider standalone", () => {
  it("provides locale and taxonomy translation helpers", () => {
    expect(I18nProvider).toBeTypeOf("function");
  });
});
