import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ProductImage } from "@/components/ProductImage";

describe("ProductImage", () => {
  it("cascades through fallbackUrls on error and renders SVG fallback when exhausted", () => {
    render(
      <ProductImage
        src="https://bad.example/1.jpg"
        fallbackUrls={["https://bad.example/2.jpg"]}
        departmentSlug="lacteos-y-huevos"
        alt="Leche Gloria"
      />,
    );

    const img1 = screen.getByRole("img", { name: "Leche Gloria" });
    expect(img1).toHaveAttribute("referrerpolicy", "no-referrer");
    expect(img1).toHaveAttribute("src", "https://bad.example/1.jpg");

    fireEvent.error(img1);
    const img2 = screen.getByRole("img", { name: "Leche Gloria" });
    expect(img2).toHaveAttribute("src", "https://bad.example/2.jpg");

    fireEvent.error(img2);
    const svgFallback = screen.getByRole("img", { name: "Leche Gloria" });
    expect(svgFallback.tagName.toLowerCase()).toBe("div");
    expect(svgFallback.querySelector("svg")).not.toBeNull();
  });
});
