import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AdSlot } from "@/components/AdSlot";

afterEach(() => {
  vi.unstubAllEnvs();
  delete window.adsbygoogle;
});

describe("AdSlot", () => {
  it("returns null by default when AdSense flags are inactive", () => {
    const { container } = render(<AdSlot slotId="slot-1" variant="in-feed" />);
    expect(container.firstChild).toBeNull();
    expect(screen.queryByText("Publicidad")).not.toBeInTheDocument();
  });

  it("renders accessible CLS=0 container with min-h classes in preview mode", () => {
    vi.stubEnv("VITE_ADSENSE_PREVIEW", "true");

    const { rerender } = render(<AdSlot slotId="slot-in-feed" variant="in-feed" />);
    const asideInFeed = screen.getByRole("complementary", { name: "Publicidad" });
    expect(asideInFeed).toHaveClass("min-h-[100px]", "lg:min-h-[90px]");
    expect(screen.getByText("Publicidad")).toBeInTheDocument();

    rerender(<AdSlot slotId="slot-sidebar" variant="sidebar" />);
    const asideSidebar = screen.getByRole("complementary", { name: "Publicidad" });
    expect(asideSidebar).toHaveClass("hidden", "lg:flex", "min-h-[250px]");

    rerender(<AdSlot slotId="slot-mid" variant="mid-detail" />);
    const asideMid = screen.getByRole("complementary", { name: "Publicidad" });
    expect(asideMid).toHaveClass("min-h-[250px]", "lg:min-h-[90px]");

    rerender(<AdSlot slotId="slot-post" variant="post-list" />);
    const asidePost = screen.getByRole("complementary", { name: "Publicidad" });
    expect(asidePost).toHaveClass("min-h-[100px]", "lg:min-h-[90px]");
  });

  it("renders <ins class='adsbygoogle'> and pushes to window.adsbygoogle when enabled", () => {
    vi.stubEnv("VITE_ADSENSE_ENABLED", "true");
    vi.stubEnv("VITE_ADSENSE_CLIENT", "ca-pub-1234567890");
    window.adsbygoogle = [];

    const { container } = render(<AdSlot slotId="998877" variant="post-list" />);
    const ins = container.querySelector("ins.adsbygoogle");
    expect(ins).not.toBeNull();
    expect(ins?.getAttribute("data-ad-client")).toBe("ca-pub-1234567890");
    expect(ins?.getAttribute("data-ad-slot")).toBe("998877");
    expect(window.adsbygoogle).toHaveLength(1);
  });
});
