import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";

import {
  HalftoneWordmarkFooter,
  hwfFitSize,
  hwfHex,
  hwfRadius,
  hwfStep,
  hwfWarmth,
} from "./HalftoneWordmarkFooter";

describe("halftone helpers", () => {
  it("parses hex colours", () => {
    expect(hwfHex("#f2efe8")).toEqual([242, 239, 232]);
    expect(hwfHex("#fff")).toEqual([255, 255, 255]);
    expect(hwfHex("teal")).toBeNull();
  });

  it("sizes dots by area and clamps coverage", () => {
    expect(hwfRadius(0, 6)).toBe(0);
    expect(hwfRadius(1, 6)).toBeCloseTo(3.36);
    expect(hwfRadius(2, 6)).toBe(hwfRadius(1, 6));
    expect(hwfRadius(0.25, 6)).toBeCloseTo(hwfRadius(1, 6) / 2);
  });

  it("springs a displaced dot home and to rest", () => {
    let s: [number, number, number, number] = [20, 0, 0, 0];
    for (let i = 0; i < 400; i++) s = hwfStep(s[0], s[1], s[2], s[3], 0, 0, -1e5, -1e5, 80);
    expect(Math.abs(s[0])).toBeLessThan(0.01);
    expect(Math.abs(s[2])).toBeLessThan(0.01);
  });

  it("warms with distance from home and fits the word to the width", () => {
    expect(hwfWarmth(0, 0, 0, 0, 28)).toBe(0);
    expect(hwfWarmth(56, 0, 0, 0, 28)).toBe(1);
    expect(hwfFitSize(200, 1000)).toBe(500);
    expect(hwfFitSize(0, 1000)).toBe(0);
  });
});

describe("HalftoneWordmarkFooter", () => {
  it("names the wordmark for screen readers and routes in-app links", () => {
    render(
      <MemoryRouter>
        <HalftoneWordmarkFooter
          wordmark="CORE"
          label="CORE"
          palette={{ background: "#0e1012", ink: "#f2efe8", warm: "#d99a2b" }}
          columns={[
            {
              title: "Workspace",
              links: [{ label: "Sign in", href: "/login" }, { label: "Plain text" }],
            },
          ]}
        />
      </MemoryRouter>,
    );
    expect(screen.getByRole("contentinfo")).toHaveTextContent("CORE");
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login");
    expect(screen.queryByRole("link", { name: "Plain text" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Back to top/ })).toBeInTheDocument();
  });
});
