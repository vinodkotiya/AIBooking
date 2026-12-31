import "@testing-library/jest-dom/vitest";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { PublicProvider } from "../../../api/publicApi";
import { ProviderList } from "./ProviderList";

afterEach(cleanup);

const mk = (id: string, name: string) => ({ id, name, description: "", image_url: null }) as PublicProvider;

describe("ProviderList order", () => {
  it("renders providers in the received order and selects the clicked one", () => {
    const providers = [mk("p3", "Zed"), mk("p1", "Amy"), mk("p2", "Bob")];
    const onSelect = vi.fn();
    render(<ProviderList providers={providers} onSelect={onSelect} />);
    const labels = screen.getAllByRole("button", { name: /^Select / }).map((b) => b.getAttribute("aria-label"));
    expect(labels).toEqual(["Select Zed", "Select Amy", "Select Bob"]);
    fireEvent.click(screen.getByRole("button", { name: "Select Amy" }));
    expect(onSelect).toHaveBeenCalledWith(providers[1]);
  });
});
