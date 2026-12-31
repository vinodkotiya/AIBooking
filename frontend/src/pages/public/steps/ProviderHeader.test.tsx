import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProviderHeader } from "./ProviderHeader";

const base = { id: "p1", name: "Dr Ann Lee", description: "" };

describe("ProviderHeader", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("shows the name and photo when image_url is set", async () => {
    render(<ProviderHeader provider={{ ...base, image_url: "https://img.example.com/a.png" }} />);
    expect(screen.getByText("Dr Ann Lee")).toBeInTheDocument();
    expect((await screen.findByRole("img", { name: "Dr Ann Lee" })).getAttribute("src")).toBe(
      "https://img.example.com/a.png",
    );
    expect(screen.queryByTestId("provider-initials")).toBeNull();
  });

  it("shows initials when there is no image_url", () => {
    render(<ProviderHeader provider={{ ...base, image_url: null }} />);
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.getByTestId("provider-initials").textContent).toBe("DA");
    expect(screen.getByText("Dr Ann Lee")).toBeInTheDocument();
  });

  it("falls back to initials when the image fails to load", async () => {
    class BrokenImage extends EventTarget {
      referrerPolicy = "";
      crossOrigin: string | null = null;
      set src(_v: string) {
        queueMicrotask(() => this.dispatchEvent(new Event("error")));
      }
    }
    vi.stubGlobal("Image", BrokenImage);
    render(<ProviderHeader provider={{ ...base, image_url: "https://img.example.com/broken.png" }} />);
    await waitFor(() => expect(screen.getByTestId("provider-initials")).toBeInTheDocument());
    expect(screen.queryByRole("img")).toBeNull();
  });
});


