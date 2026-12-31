import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ColorModeProvider } from "./ColorModeProvider";
import { ModeToggle } from "./ModeToggle";
import { TenantScope } from "./TenantScope";
import { ThemePicker } from "./ThemePicker";
import type { TenantTheme } from "./themes";

type Listener = (e: MediaQueryListEvent) => void;

function mockMatchMedia(initialDark: boolean) {
  let matches = initialDark;
  const listeners = new Set<Listener>();
  const mql = {
    get matches() {
      return matches;
    },
    media: "(prefers-color-scheme: dark)",
    addEventListener: (_: string, l: Listener) => listeners.add(l),
    removeEventListener: (_: string, l: Listener) => listeners.delete(l),
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => true,
    onchange: null,
  };
  window.matchMedia = vi.fn().mockImplementation(() => mql) as unknown as typeof window.matchMedia;
  return {
    set(dark: boolean) {
      matches = dark;
      act(() => {
        listeners.forEach((l) => l({ matches: dark } as MediaQueryListEvent));
      });
    },
  };
}

function chooseMode(label: "Light" | "Dark" | "System") {
  const trigger = screen.getByRole("button", { name: "Color mode" });
  // Radix opens the menu on pointerdown (primary button) or keyboard.
  fireEvent.pointerDown(trigger, { button: 0, ctrlKey: false, pointerType: "mouse" });
  if (!screen.queryByRole("menuitem", { name: label })) {
    fireEvent.keyDown(trigger, { key: "Enter" });
  }
  fireEvent.click(screen.getByRole("menuitem", { name: label }));
}

describe("theme module examples", () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.classList.remove("dark");
    // Radix needs these in jsdom.
    Element.prototype.hasPointerCapture ??= () => false;
    Element.prototype.releasePointerCapture ??= () => {};
    Element.prototype.scrollIntoView ??= () => {};
  });
  afterEach(() => cleanup());

  it("TenantScope sets data-theme from the theme prop", () => {
    render(
      <TenantScope theme="wellness">
        <span>child</span>
      </TenantScope>,
    );
    expect(screen.getByText("child").parentElement).toHaveAttribute("data-theme", "wellness");
  });

  it("TenantScope falls back to neutral for an unknown theme", () => {
    render(
      <TenantScope theme="bogus">
        <span>child</span>
      </TenantScope>,
    );
    expect(screen.getByText("child").parentElement).toHaveAttribute("data-theme", "neutral");
  });

  it("ModeToggle Dark adds .dark and saves color-mode; Light removes it", () => {
    mockMatchMedia(false);
    render(
      <ColorModeProvider>
        <ModeToggle />
      </ColorModeProvider>,
    );
    chooseMode("Dark");
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(localStorage.getItem("color-mode")).toBe("dark");

    chooseMode("Light");
    expect(document.documentElement.classList.contains("dark")).toBe(false);
    expect(localStorage.getItem("color-mode")).toBe("light");
  });

  it("system mode follows matchMedia change events", () => {
    const mm = mockMatchMedia(false);
    render(
      <ColorModeProvider>
        <ModeToggle />
      </ColorModeProvider>,
    );
    // No stored value: defaults to system, light OS.
    expect(document.documentElement.classList.contains("dark")).toBe(false);
    mm.set(true);
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    mm.set(false);
    expect(document.documentElement.classList.contains("dark")).toBe(false);
  });

  it("explicit light ignores matchMedia changes", () => {
    const mm = mockMatchMedia(false);
    localStorage.setItem("color-mode", "light");
    render(
      <ColorModeProvider>
        <ModeToggle />
      </ColorModeProvider>,
    );
    mm.set(true);
    expect(document.documentElement.classList.contains("dark")).toBe(false);
  });

  describe("ThemePicker", () => {
    function Harness({ onChange }: { onChange: (t: TenantTheme) => void }) {
      const [v, setV] = useState<TenantTheme>("neutral");
      return (
        <ThemePicker
          value={v}
          onChange={(t) => {
            setV(t);
            onChange(t);
          }}
        />
      );
    }

    it("clicking a radio calls onChange with that theme", () => {
      const onChange = vi.fn();
      render(<Harness onChange={onChange} />);
      fireEvent.click(screen.getByRole("radio", { name: "Warm" }));
      expect(onChange).toHaveBeenCalledWith("warm");
      expect(screen.getByRole("radio", { name: "Warm" })).toHaveAttribute("aria-checked", "true");
    });

    it("arrow keys move the selection and focus, wrapping around", () => {
      const onChange = vi.fn();
      render(<Harness onChange={onChange} />);
      const radio = (n: string) => screen.getByRole("radio", { name: n });

      fireEvent.keyDown(radio("Neutral"), { key: "ArrowRight" });
      expect(onChange).toHaveBeenLastCalledWith("wellness");
      expect(radio("Wellness")).toHaveAttribute("aria-checked", "true");
      expect(radio("Wellness")).toHaveFocus();

      fireEvent.keyDown(radio("Wellness"), { key: "ArrowLeft" });
      expect(onChange).toHaveBeenLastCalledWith("neutral");

      fireEvent.keyDown(radio("Neutral"), { key: "ArrowLeft" });
      expect(onChange).toHaveBeenLastCalledWith("warm");
      expect(radio("Warm")).toHaveAttribute("aria-checked", "true");
    });
  });
});
