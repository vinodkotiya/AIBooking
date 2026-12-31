import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { HeaderTitle } from "./PublicBookingFlow";

describe("HeaderTitle logo", () => {
  it("renders the logo before the name when logo_url is set", () => {
    render(<HeaderTitle name="Acme" logoUrl="https://x.test/l.png" />);
    const img = screen.getByRole("img", { name: "Acme" });
    expect(img.getAttribute("src")).toBe("https://x.test/l.png");
    expect(img.className).toContain("h-8");
    expect(screen.getByText("Acme")).toBeTruthy();
  });

  it("hides the image on error but keeps the name", () => {
    render(<HeaderTitle name="Acme" logoUrl="https://x.test/bad.png" />);
    fireEvent.error(screen.getByRole("img", { name: "Acme" }));
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.getByText("Acme")).toBeTruthy();
  });

  it("renders no image without a logo", () => {
    render(<HeaderTitle name="Acme" logoUrl={null} />);
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.getByText("Acme")).toBeTruthy();
  });
});
