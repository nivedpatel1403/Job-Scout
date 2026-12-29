import { describe, expect, it } from "vitest";
import { formatDisplayDate } from "./formatDate";

describe("formatDisplayDate", () => {
  it("formats ISO timestamps into compact readable dates", () => {
    expect(formatDisplayDate("2026-11-27T10:51:02+00:00")).toMatch(/Nov 2[78], 2026/);
    expect(formatDisplayDate("2026-12-26")).toMatch(/Dec 26, 2026/);
  });

  it("keeps relative labels and empty values safe", () => {
    expect(formatDisplayDate("2h ago")).toBe("2h ago");
    expect(formatDisplayDate("")).toBe("");
    expect(formatDisplayDate(null)).toBe("");
  });
});
