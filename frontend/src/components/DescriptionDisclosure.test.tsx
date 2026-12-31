import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DescriptionDisclosure } from "./DescriptionDisclosure";

describe("DescriptionDisclosure", () => {
  it("is collapsed by default and toggles aria-expanded", () => {
    render(<DescriptionDisclosure text={"line one\nline two"} />);
    const btn = screen.getByRole("button", { name: "More" });
    expect(btn).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText(/line one/)).not.toBeInTheDocument();
    fireEvent.click(btn);
    const less = screen.getByRole("button", { name: "Less" });
    expect(less).toHaveAttribute("aria-expanded", "true");
    expect(less).toHaveAttribute("aria-controls");
    expect(screen.getByText(/line one/)).toHaveClass("whitespace-pre-line");
  });

  it("renders nothing for empty or whitespace text", () => {
    const { container, rerender } = render(<DescriptionDisclosure text="" />);
    expect(container).toBeEmptyDOMElement();
    rerender(<DescriptionDisclosure text={"  \n "} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("does not propagate toggle clicks to the parent", () => {
    const onParent = vi.fn();
    render(
      <div onClick={onParent}>
        <DescriptionDisclosure text="hello" />
      </div>,
    );
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    expect(onParent).not.toHaveBeenCalled();
  });
});
