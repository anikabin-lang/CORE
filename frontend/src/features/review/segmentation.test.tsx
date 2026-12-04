import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";

import { Overlay } from "./Overlay";
import { Fractions, PredictionCard } from "./PredictionCard";
import type { Prediction } from "./queries";
import { SegmentationSummary } from "./SegmentationSummary";

vi.mock("../organizations/OrgContext", () => ({ useOrg: () => ({ orgId: "org" }) }));

const base = {
  taxonomy: { id: "core-materials-cdwseg", version: "0.1" },
  model: { name: "core-seg-e2-seed123-repro", version: "v1.0" },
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

test("shows visible-area percentages, the model, and its limits", () => {
  const onOpacity = vi.fn();
  render(<SegmentationSummary predictions={predictions} opacity={0.5} onOpacity={onOpacity} />);

  expect(screen.getByText("Estimated visible-area percentage")).toBeInTheDocument();
  const timber = screen.getByRole("row", { name: /Timber/ });
  expect(timber).toHaveTextContent("100%");
  expect(timber).toHaveTextContent("20%");
  const bin = screen.getByRole("row", { name: /container \(not a material\)/ });
  expect(bin).toHaveTextContent("—");
  expect(screen.getByText(/Pixels classed as a material: 20%/)).toBeInTheDocument();
  expect(screen.getByText("core-seg-e2-seed123-repro v1.0")).toBeInTheDocument();
  expect(screen.getByText("Research baseline")).toBeInTheDocument();
  expect(screen.getByRole("note")).toHaveTextContent(/Brick, glass, ceramics/);
  expect(screen.getByRole("note")).toHaveTextContent(/never weight, volume or quantity/);
  expect(document.body).not.toHaveTextContent(/confidence \d|kg|tonne/i);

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

test("paints each mask in its class colour at the chosen opacity", () => {
  const relabelled = region("r", "timber", 0.1, {
    review_status: "corrected",
    current_review: { decision: "corrected", corrected_label: "concrete" },
  });
  const { container } = render(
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
});

test("composition is described as a share of material, not of the photograph", () => {
  render(<Fractions items={[{ label: "timber", fraction: 1 }]} basis="visible_area_fraction" />);
  expect(screen.getByText(/Share of the visible material/)).toBeInTheDocument();
});

test("the container card says it is not a material", () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <PredictionCard mark="1" prediction={predictions[0]!} canReview={false} labels={[]} />
    </QueryClientProvider>,
  );
  const card = screen.getByRole("article", { name: /Skip bin \/ container/ });
  expect(card).toHaveTextContent("Region (not a material): Skip bin / container");
  expect(card).not.toHaveTextContent("Material region");
});
