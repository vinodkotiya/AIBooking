import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import fc from "fast-check";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RateLimitError } from "../../api/client";
import { requestManageLinks } from "../../api/manageApi";
import LookupBox from "./LookupBox";

vi.mock("../../api/manageApi", () => ({ requestManageLinks: vi.fn() }));

const mockRequest = vi.mocked(requestManageLinks);
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

beforeEach(() => {
  mockRequest.mockReset();
});
afterEach(cleanup);

async function submit(value: string) {
  const input = screen.getByLabelText("Email");
  fireEvent.change(input, { target: { value } });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "View booking" }));
  });
}

const word = fc.stringMatching(/^[a-z0-9]{1,8}$/);
const validEmail = fc
  .tuple(word, word, fc.stringMatching(/^[a-z]{2,3}$/))
  .map(([l, d, t]) => `${l}@${d}.${t}`);
const spaces = fc.constantFrom("", " ", "  ");

describe("LookupBox", () => {
  // Feature: manage-booking-emails, Property 27: Lookup box
  // **Validates: Requirements 18.2, 18.3**
  it("sends the trimmed valid email once and names it in the message", async () => {
    await fc.assert(
      fc.asyncProperty(validEmail, spaces, spaces, async (email, pre, post) => {
        mockRequest.mockReset();
        mockRequest.mockResolvedValue(undefined as never);
        const { unmount } = render(<LookupBox slug="acme" />);
        await submit(`${pre}${email}${post}`);
        expect(mockRequest).toHaveBeenCalledTimes(1);
        expect(mockRequest).toHaveBeenCalledWith("acme", email);
        expect(
          screen.getByText(`If you have upcoming bookings, we've emailed the links to ${email}.`),
        ).toBeInTheDocument();
        unmount();
      }),
      { numRuns: 50 },
    );
  }, 60_000);

  // Feature: manage-booking-emails, Property 27: Lookup box
  // **Validates: Requirements 18.2, 18.3**
  it("shows a field error and sends nothing for invalid input", async () => {
    await fc.assert(
      fc.asyncProperty(
        fc.string({ maxLength: 20 }).filter((s) => !EMAIL_RE.test(s.trim())),
        async (value) => {
          mockRequest.mockReset();
          const { unmount } = render(<LookupBox slug="acme" />);
          await submit(value);
          expect(mockRequest).not.toHaveBeenCalled();
          expect(screen.getByText("Enter a valid email address.")).toBeInTheDocument();
          unmount();
        },
      ),
      { numRuns: 50 },
    );
  }, 60_000);

  it("shows the rate limit text on 429", async () => {
    mockRequest.mockRejectedValue(new RateLimitError(30, undefined));
    render(<LookupBox slug="acme" />);
    await submit("a@b.co");
    expect(
      screen.getByText("Too many requests. Please wait a few minutes and try again."),
    ).toBeInTheDocument();
  });

  it("shows a generic error on other failures", async () => {
    mockRequest.mockRejectedValue(new Error("boom"));
    render(<LookupBox slug="acme" />);
    await submit("a@b.co");
    expect(screen.getByText("Something went wrong. Please try again.")).toBeInTheDocument();
  });

  it("disables the button while the request is pending", async () => {
    let resolve!: () => void;
    mockRequest.mockReturnValue(new Promise<void>((r) => (resolve = r)) as never);
    render(<LookupBox slug="acme" />);
    await submit("a@b.co");
    expect(screen.getByRole("button", { name: "View booking" })).toBeDisabled();
    await act(async () => resolve());
    expect(screen.getByRole("button", { name: "View booking" })).toBeEnabled();
  });

  it("renders the heading and min-h-11 controls", () => {
    render(<LookupBox slug="acme" />);
    expect(screen.getByText("Already have a booking?")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveClass("min-h-11");
    expect(screen.getByRole("button", { name: "View booking" })).toHaveClass("min-h-11");
  });
});
