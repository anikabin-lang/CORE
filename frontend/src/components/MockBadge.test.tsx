import { render, screen } from "@testing-library/react";

import { MockBadge, SourceBadge, isMockSource } from "./MockBadge";

describe("mock data indicator", () => {
  it("recognises only source=mock", () => {
    expect(isMockSource("mock")).toBe(true);
    for (const source of ["live", "", null, undefined, "MOCK"])
      expect(isMockSource(source)).toBe(false);
  });

  it("says MOCK DATA and explains it is not real model output", () => {
    render(<MockBadge />);
    expect(screen.getByText("MOCK DATA")).toBeVisible();
    expect(screen.getByTitle(/not real model output/i)).toBeInTheDocument();
  });

  it("shows for mock sources and stays silent for live ones", () => {
    const { rerender } = render(<SourceBadge source="mock" />);
    expect(screen.getByText("MOCK DATA")).toBeInTheDocument();
    rerender(<SourceBadge source="live" />);
    expect(screen.queryByText("MOCK DATA")).not.toBeInTheDocument();
  });
});
