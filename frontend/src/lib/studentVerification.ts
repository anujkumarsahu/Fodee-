import type { StudentVerification } from "@/types";

type VerificationState = Pick<StudentVerification, "status" | "expires_at">;

export function isStudentVerificationActive(verification: VerificationState, now = Date.now()): boolean {
  return verification.status === "approved" && (!verification.expires_at || Date.parse(verification.expires_at) > now);
}

export function isStudentVerificationExpired(verification: VerificationState, now = Date.now()): boolean {
  return verification.status === "approved" && !!verification.expires_at && Date.parse(verification.expires_at) <= now;
}
