import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ImageWithFallback } from "./ImageWithFallback";

describe("ImageWithFallback", () => {
  it("renders the image when src loads", () => {
    render(<ImageWithFallback src="https://example.com/a.png" alt="Massage" />);
    expect(screen.getByRole("img", { name: "Massage" })).toBeInTheDocument();
    expect(screen.queryByTestId("image-placeholder")).not.toBeInTheDocument();
  });

  it("swaps to a placeholder when the image fails to load", () => {
    render(<ImageWithFallback src="https://example.com/broken.png" alt="Massage" />);
    fireEvent.error(screen.getByRole("img", { name: "Massage" }));
    expect(screen.getByTestId("image-placeholder")).toBeInTheDocument();
    expect(screen.queryByAltText("Massage")).not.toBeInTheDocument();
  });

  it("shows the placeholder when there is no src", () => {
    render(<ImageWithFallback src={null} alt="Massage" />);
    expect(screen.getByTestId("image-placeholder")).toBeInTheDocument();
  });
});
