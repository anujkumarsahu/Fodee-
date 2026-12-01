import { describe, expect, it } from "vitest";
import { isStudentVerificationActive, isStudentVerificationExpired } from "./studentVerification";

describe("student verification status", () => {
  const now = Date.parse("2026-11-30T12:00:00Z");

  it("recognizes approved verifications that have not expired", () => {
    expect(isStudentVerificationActive({ status: "approved", expires_at: "2026-12-01T00:00:00Z" }, now)).toBe(true);
    expect(isStudentVerificationExpired({ status: "approved", expires_at: "2026-12-01T00:00:00Z" }, now)).toBe(false);
  });

  it("allows an expired approval to be renewed", () => {
    const verification = { status: "approved", expires_at: "2026-11-29T00:00:00Z" };
    expect(isStudentVerificationActive(verification, now)).toBe(false);
    expect(isStudentVerificationExpired(verification, now)).toBe(true);
  });

  it("keeps approvals without an expiry active and does not treat pending requests as expired", () => {
    expect(isStudentVerificationActive({ status: "approved", expires_at: null }, now)).toBe(true);
    expect(isStudentVerificationExpired({ status: "pending", expires_at: null }, now)).toBe(false);
  });
});
