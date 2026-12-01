import { describe, expect, it } from "vitest";
import { days, discountLabel, money, timeRange, titleCase } from "./format";

describe("format helpers", () => {
  it("formats USD and INR", () => {
    expect(money("76.00")).toBe("$76.00");
    expect(money("100", "INR")).toContain("₹");
  });
  it("describes days and time windows", () => {
    expect(days([])).toBe("Every day");
    expect(days([0, 4])).toBe("Mon, Fri");
    expect(timeRange("16:00:00", "18:00:00")).toBe("16:00–18:00");
    expect(timeRange(null, null)).toBe("All day");
  });
  it("labels discounts", () => {
    expect(discountLabel("percent", "20.00")).toBe("20% off");
    expect(discountLabel("fixed", "5.00")).toBe("$5.00 off");
  });
  it("title-cases snake case", () => expect(titleCase("happy_hour")).toBe("Happy Hour"));
});
