import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";

import { buildDecodedMask, _clearMaskCacheForTest, _seedMaskCacheForTest } from "./maskCache";
import { MaterialLegend, Overlay } from "./Overlay";
import { Fractions, PredictionCard } from "./PredictionCard";
import type { Prediction } from "./queries";
import { SegmentationSummary } from "./SegmentationSummary";

vi.mock("../organizations/OrgContext", () => ({ useOrg: () => ({ orgId: "org" }) }));

const base = {
  taxonomy: { id: "core-materials-cdwseg", version: "0.1" },
  model: { name: "core-seg-e2-seed123-repro", version: "v1.0" },
  source: "live",
  created_at: "2026-12-05T10:00:00Z",
  review_status: "unreviewed",
  current_review: null,
  confidence: null,
  bbox: null,
  polygons: null,
  composition: null,
};
const region = (id: string, label: string, area: number, extra: object = {}) =>
  ({
    ...base,
    id,
    type: "region",
    label,
    area_fraction: area,
    mask: { url: `http://storage.test/${id}.png`, format: "png", width: 4, height: 3 },
    ...extra,
  }) as unknown as Prediction;
const composition = {
  ...base,
  id: "c",
  type: "composition",
  label: null,
  composition: {
    basis: "visible_area_fraction",
    components: [{ label: "timber", fraction: 1 }],
  },
} as unknown as Prediction;
const predictions = [region("a", "container", 0.6), region("b", "timber", 0.2), composition];

afterEach(() => {
  _clearMaskCacheForTest();
});

test("shows visible-area percentages and model provenance without warning cards", () => {
  const onOpacity = vi.fn();
  render(<SegmentationSummary predictions={predictions} opacity={0.5} onOpacity={onOpacity} />);

  expect(screen.getByText("Estimated visible-area percentage")).toBeInTheDocument();
  const timber = screen.getByRole("row", { name: /Timber/ });
  expect(timber).toHaveTextContent("100%");
  expect(timber).toHaveTextContent("20%");
  const bin = screen.getByRole("row", { name: /Skip bin \/ container/ });
  expect(bin).toHaveTextContent("—");
  expect(
    screen.getByText(/Pixels classed as a material: 20% of visible photograph area/),
  ).toBeInTheDocument();
  expect(screen.getByText("core-seg-e2-seed123-repro v1.0")).toBeInTheDocument();
  expect(screen.getByText("Live AI")).toBeInTheDocument();
  expect(screen.queryByText(/Research baseline/i)).not.toBeInTheDocument();
  expect(screen.queryByText(/Measurement note/i)).not.toBeInTheDocument();
  expect(screen.queryByText(/Brick, glass, ceramics/i)).not.toBeInTheDocument();
  expect(document.body).not.toHaveTextContent(/\bconfidence\b|\bkg\b|tonne/i);

  fireEvent.change(screen.getByRole("slider", { name: /Overlay opacity/ }), {
    target: { value: "80" },
  });
  expect(onOpacity).toHaveBeenCalledWith(0.8);
});

test("shows nothing for another taxonomy (the mock)", () => {
  const mock = region("m", "timber", 0.2, { taxonomy: { id: "mock-materials", version: "0" } });
  const { container } = render(
    <SegmentationSummary predictions={[mock]} opacity={0.5} onOpacity={() => {}} />,
  );
  expect(container).toBeEmptyDOMElement();
});

test("paints each mask in its class colour and spotlights the selected category", () => {
  const relabelled = region("r", "timber", 0.1, {
    review_status: "corrected",
    current_review: { decision: "corrected", corrected_label: "concrete" },
  });
  const { container, rerender } = render(
    <Overlay
      predictions={[predictions[1]!, relabelled].map((item, i) => ({ mark: String(i), item }))}
      added={[]}
      draft={null}
      maskOpacity={0.7}
    />,
  );
  const [timber, corrected] = container.querySelectorAll<HTMLElement>("[data-label]");
  expect(timber!.style.background).toBe("rgb(255, 127, 14)");
  expect(timber!.style.opacity).toBe("0.7");
  expect(corrected!.style.background).toBe("rgb(31, 119, 180)");

  rerender(
    <Overlay
      predictions={[predictions[1]!, relabelled].map((item, i) => ({ mark: String(i), item }))}
      added={[]}
      draft={null}
      maskOpacity={0.5}
      selectedPredictionId="b"
    />,
  );
  const [selectedTimber, dimmedConcrete] = container.querySelectorAll<HTMLElement>("[data-label]");
  expect(selectedTimber!.getAttribute("data-selected")).toBe("true");
  expect(Number(selectedTimber!.style.opacity)).toBeGreaterThan(0.6);
  expect(dimmedConcrete!.getAttribute("data-dimmed")).toBe("true");
  expect(Number(dimmedConcrete!.style.opacity)).toBeLessThan(0.2);
});

test("interactive MaterialLegend toggles selected material and separates container", () => {
  const onSelect = vi.fn();
  render(
    <MaterialLegend
      predictions={predictions}
      decodedMasks={new Map()}
      selectedPredictionId="b"
      onSelect={onSelect}
    />,
  );

  const timberBtn = screen.getByRole("button", { name: /Timber/ });
  const containerBtn = screen.getByRole("button", { name: /Skip bin \/ container/ });
  expect(timberBtn).toHaveAttribute("aria-pressed", "true");
  expect(containerBtn).toHaveTextContent("Non-material / container");

  fireEvent.click(timberBtn);
  expect(onSelect).toHaveBeenCalledWith(null);
  fireEvent.click(containerBtn);
  expect(onSelect).toHaveBeenCalledWith("a");
});

test("composition is described as a share of material, not of the photograph", () => {
  render(<Fractions items={[{ label: "timber", fraction: 1 }]} basis="visible_area_fraction" />);
  expect(screen.getByText(/Share of the visible material/)).toBeInTheDocument();
});

test("the container card says it is not a material and shows exact PNG pixel metrics", () => {
  // 4x3 mask with 6 foreground pixels in right half (x: 2..3, y: 0..2).
  const rgba = new Uint8ClampedArray(4 * 3 * 4);
  for (let y = 0; y < 3; y++) {
    for (let x = 2; x < 4; x++) {
      const i = (y * 4 + x) * 4;
      rgba[i] = 255;
      rgba[i + 1] = 255;
      rgba[i + 2] = 255;
      rgba[i + 3] = 255;
    }
  }
  const decoded = buildDecodedMask(4, 3, rgba);
  _seedMaskCacheForTest("a:4x3", decoded);

  render(
    <QueryClientProvider client={new QueryClient()}>
      <PredictionCard
        mark="1"
        prediction={predictions[0]!}
        canReview={false}
        decodedMask={decoded}
      />
    </QueryClientProvider>,
  );
  const card = screen.getByRole("article", { name: /Skip bin \/ container/ });
  expect(card).toHaveTextContent("Not a material");
  expect(card).toHaveTextContent("6 / 12 px");
  expect(card).toHaveTextContent("50% of photograph");
  expect(card).not.toHaveTextContent(/confidence|bounding box/i);
});
