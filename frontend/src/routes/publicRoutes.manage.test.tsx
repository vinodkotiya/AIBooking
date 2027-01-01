import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render, screen } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { NotFoundError } from "@/api/client";
import { ColorModeProvider } from "@/theme";

const getManage = vi.fn();
vi.mock("@/api/manageApi", async (orig) => ({
  ...(await orig<typeof import("@/api/manageApi")>()),
  getManage: (...args: unknown[]) => getManage(...args),
}));

import { publicRoutes } from "./publicRoutes";

describe("/manage/:token route", () => {
  it("renders the Manage page and shows not-found text on 404", async () => {
    getManage.mockRejectedValue(new NotFoundError("nope"));
    const router = createMemoryRouter(publicRoutes, { initialEntries: ["/manage/abc"] });
    render(<ColorModeProvider><RouterProvider router={router} /></ColorModeProvider>);
    expect(await screen.findByText(/not valid or has expired/i)).toBeTruthy();
    expect(getManage).toHaveBeenCalled();
    expect(getManage.mock.calls[0][0]).toBe("abc");
  });
});

describe("staticwebapp.config.json", () => {
  const cfg = JSON.parse(readFileSync(resolve(process.cwd(), "staticwebapp.config.json"), "utf8"));

  it("rewrites navigation to /index.html", () => {
    expect(cfg.navigationFallback.rewrite).toBe("/index.html");
  });

  it("does not exclude /manage/{token}", () => {
    const token = "Ab_-0123456789abcdefghijklmnopqrstuvwxyzABCDEFG";
    const path = `/manage/${token}`;
    const toRe = (g: string) => {
      const braces = g.replace(/\{([^}]*)\}/g, (_, m: string) => `(${m.split(",").join("|")})`);
      return new RegExp("^" + braces.replace(/[.+^$|\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\\\|/g, "|") + "$");
    };
    for (const g of cfg.navigationFallback.exclude as string[]) {
      expect(g.startsWith("/manage")).toBe(false);
      expect(toRe(g).test(path)).toBe(false);
    }
  });
});

