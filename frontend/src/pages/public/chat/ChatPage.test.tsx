import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ColorModeProvider } from "../../../theme";
import ChatPage, { chatErrorMessage } from "./ChatPage";
import { RateLimitError } from "@/api/client";

let fetchMock: ReturnType<typeof vi.fn>;

function renderPage() {
  return render(
    <ColorModeProvider>
      <MemoryRouter initialEntries={["/chat/acme"]}>
        <Routes>
          <Route path="/chat/:slug" element={<ChatPage />} />
        </Routes>
      </MemoryRouter>
    </ColorModeProvider>,
  );
}

beforeEach(() => {
  fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.includes("/v1/agent/chat")) {
      return new Response(
        JSON.stringify({ reply: "We have a Haircut.", conversation_id: "c1", tools_used: ["list_services"] }),
        { status: 200 },
      );
    }
    return new Response(JSON.stringify({ name: "Acme Spa", timezone: "UTC", tenant_slug: "acme" }), { status: 200 });
  });
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

describe("ChatPage", () => {
  it("sends a message with the tenant slug and shows the reply", async () => {
    renderPage();
    const input = await screen.findByLabelText("Your message");
    fireEvent.change(input, { target: { value: "What services?" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("We have a Haircut.")).toBeTruthy();
    const call = fetchMock.mock.calls.find((c) => String(c[0]).includes("/v1/agent/chat"))!;
    expect(String(call[0])).toContain("tenant_slug=acme");
    expect(JSON.parse(String((call[1] as RequestInit).body)).message).toBe("What services?");
  });

  it("shows an error when the assistant fails", async () => {
    fetchMock.mockImplementation(async (input: RequestInfo | URL) =>
      String(input).includes("/v1/agent/chat")
        ? new Response(JSON.stringify({ detail: "x" }), { status: 502 })
        : new Response(JSON.stringify({ name: "Acme Spa", timezone: "UTC", tenant_slug: "acme" }), { status: 200 }),
    );
    renderPage();
    fireEvent.change(await screen.findByLabelText("Your message"), { target: { value: "hi" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText(/temporarily unavailable/)).toBeTruthy();
  });

  it("maps rate limiting to a friendly message", () => {
    expect(chatErrorMessage(new RateLimitError(5))).toMatch(/too quickly/);
  });
});
