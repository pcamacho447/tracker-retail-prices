import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { InfoPopover } from "@/components/ui/info-popover";

describe("InfoPopover", () => {
  it("has >=44px touch target and opens on click/tap", async () => {
    const user = userEvent.setup();
    render(
      <InfoPopover label="Info stock Tottus">
        Stock online sin confirmar en Tottus.
      </InfoPopover>,
    );

    const btn = screen.getByRole("button", { name: "Info stock Tottus" });
    expect(btn.className).toContain("min-h-11");
    expect(btn.className).toContain("min-w-11");

    await user.click(btn);
    expect(
      await screen.findByText("Stock online sin confirmar en Tottus."),
    ).toBeInTheDocument();
  });
});
