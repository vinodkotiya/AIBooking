import { describe, expect, it } from "vitest";
import { DEFAULT_PROVIDER_LABEL, lower, pluralize, withArticle } from "./providerLabel";

describe("providerLabel", () => {
  it("defaults to Provider", () => {
    expect(DEFAULT_PROVIDER_LABEL).toBe("Provider");
    expect(lower(undefined)).toBe("provider");
    expect(pluralize("")).toBe("Providers");
  });
  it("chooses a/an", () => {
    expect(withArticle("Consultant")).toBe("a consultant");
    expect(withArticle("Advisor")).toBe("an advisor");
    expect(withArticle("Psychic reader")).toBe("a psychic reader");
  });
  it("pluralizes", () => {
    expect(pluralize("Therapist")).toBe("Therapists");
    expect(pluralize("Mistress")).toBe("Mistress");
  });
});
