import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { BillBreakdown } from "./shared";
import type { Bill } from "@/types";

const bill: Bill = {
  id: 1, bill_number: "FD-1", branch: 1, branch_name: "Main", restaurant_name: "Taco Spot", status: "priced", currency: "USD",
  subtotal: "100.00", discount_total: "24.00", discounted_subtotal: "76.00", tax_rate_percent: "8.60", tax_total: "6.54", total_payable: "82.54",
  items: [{ id: 1, name: "Tacos", quantity: 2, unit_price: "50.00", line_total: "100.00" }],
  discounts: [{ rule_name: "Happy hour", kind: "happy_hour", amount: "20.00", sequence: 1 }, { rule_name: "Student", kind: "student", amount: "4.00", sequence: 2 }],
  paid_at: null, created_at: "2026-11-23T10:00:00Z",
};

describe("BillBreakdown", () => {
  it("displays the backend-computed totals without recalculating", () => {
    render(<BillBreakdown bill={bill} />);
    expect(screen.getByText("$82.54")).toBeInTheDocument();
    expect(screen.getByText("− $20.00")).toBeInTheDocument();
    expect(screen.getByText("Happy hour")).toBeInTheDocument();
  });
});
