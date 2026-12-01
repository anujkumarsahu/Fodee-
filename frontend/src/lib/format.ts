/** Display helpers only. All money maths happens in the backend; the frontend never calculates payments. */

export function money(amount: string | number, currency = "USD"): string {
  const n = typeof amount === "string" ? Number(amount) : amount;
  if (Number.isNaN(n)) return String(amount);
  return new Intl.NumberFormat(currency === "INR" ? "en-IN" : "en-US", { style: "currency", currency }).format(n);
}

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function days(list: number[]): string {
  if (!list || list.length === 0 || list.length === 7) return "Every day";
  return [...list].sort().map((d) => DAYS[d]).join(", ");
}

export function timeRange(start: string | null, end: string | null): string {
  if (!start || !end) return "All day";
  return `${start.slice(0, 5)}–${end.slice(0, 5)}`;
}

export function discountLabel(type: "percent" | "fixed", value: string, currency = "USD"): string {
  return type === "percent" ? `${Number(value)}% off` : `${money(value, currency)} off`;
}

export function titleCase(s: string): string {
  return s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
