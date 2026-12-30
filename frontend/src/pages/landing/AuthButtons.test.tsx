import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const loginRedirect = vi.fn();
vi.mock("@azure/msal-react", () => ({
  useMsal: () => ({ instance: { loginRedirect } }),
  useIsAuthenticated: () => false,
}));

import AuthButtons from "./AuthButtons";

beforeEach(() => {
  loginRedirect.mockReset();
});
afterEach(cleanup);

describe("AuthButtons", () => {
  it.each(["Sign in", "Get started"])("%s calls loginRedirect", async (label) => {
    loginRedirect.mockResolvedValue(undefined);
    render(<AuthButtons />);
    fireEvent.click(screen.getByRole("button", { name: label }));
    await waitFor(() => expect(loginRedirect).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows an error and keeps both buttons enabled when login is cancelled", async () => {
    loginRedirect.mockImplementation(async () => {
      throw Object.assign(new Error("cancelled"), { errorCode: "user_cancelled" });
    });
    render(<AuthButtons />);
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Get started" })).toBeEnabled();
  });
});
