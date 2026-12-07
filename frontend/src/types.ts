export type Role =
  | "super_admin" | "admin" | "restaurant_owner" | "restaurant_staff"
  | "customer" | "marketing_manager" | "finance_manager" | "support_staff";

export interface User { id: number; email: string; full_name: string; mobile: string; role: Role; email_verified?: boolean }
export interface Page<T> { count: number; next: string | null; previous: string | null; results: T[] }

export interface City {
  id: number; name: string; slug: string; state: string; country_code: string; currency_code: string;
  timezone: string; tax_rate_percent: string; is_active: boolean;
}
export interface Branch {
  id: number; restaurant: number; city: number; city_slug: string; currency: string; name: string;
  address: string; phone: string; is_active: boolean;
}
export interface Restaurant {
  id: number; name: string; slug: string; description: string; category: string; cuisine: string;
  status: "pending" | "approved" | "rejected" | "suspended"; rejection_reason: string; branches: Branch[];
}
export interface MenuCategory { id: number; branch: number; name: string; sort_order: number; is_active: boolean }
export interface MenuItem {
  id: number; category: number; branch: number; name: string; description: string; price: string;
  currency: string; image: string | null; is_available: boolean;
}
export interface DiscountRule {
  id: number; branch: number; name: string; kind: string; value_type: "percent" | "fixed"; value: string;
  days_of_week: number[]; start_time: string | null; end_time: string | null; start_date: string | null;
  end_date: string | null; min_bill_amount: string; student_only: boolean; stackable: boolean; priority: number;
  is_active: boolean; is_suspended: boolean; terms: string;
}
export interface Offer {
  id: number; name: string; kind: string; value_type: "percent" | "fixed"; value: string; currency: string;
  days_of_week: number[]; start_time: string | null; end_time: string | null; student_only: boolean;
  min_bill_amount: string; terms: string; restaurant: { name: string; slug: string };
  branch: { id: number; name: string; city: string };
}
export interface BillItem { id: number; name: string; quantity: number; unit_price: string; line_total: string }
export interface Bill {
  id: number; bill_number: string; branch: number; branch_name: string; restaurant_name: string;
  status: "open" | "priced" | "paid" | "cancelled" | "expired"; lifecycle?: string; share_path?: string; expires_at?: string; void_reason?: string; currency: string; subtotal: string; discount_total: string;
  discounted_subtotal: string; tax_rate_percent: string; tax_total: string; total_payable: string;
  items: BillItem[]; discounts: { rule_name: string; kind: string; amount: string; sequence: number }[];
  paid_at: string | null; created_at: string;
}
export interface Payment {
  id: number; bill: number; bill_number: string; restaurant: string; provider: string; amount: string;
  currency: string; discount_total: string; status: string; refunded_amount: string; created_at: string;
  checkout_url?: string; checkout?: { sdk?: string; script_url: string; options: Record<string, unknown> };
}
export interface SettlementLine {
  id: number; restaurant_name: string; bill_number: string; entry_type: string; currency: string;
  gross_amount: string; fodee_fee: string; restaurant_payable: string; created_at: string;
}
export interface SettlementBatch {
  id: number; restaurant: number; restaurant_name: string; currency: string; total_payable: string;
  status: string; payout_reference: string; created_at: string;
}
export interface StudentVerification {
  id: number; method: string; institution: string; university_email: string; status: string;
  submitted_at: string; rejection_reason: string; expires_at: string | null;
  student_id_reference?: string; applicant_name?: string; applicant_email?: string; is_active?: boolean;
}
export interface ServiceChargeRule {
  id: number; restaurant: number | null; percentage: string; fixed_amount: string; basis: string;
  currency: string; is_active: boolean;
}
export interface Dashboard {
  customers: number; active_customers: number; verified_students: number; restaurants: number;
  active_restaurants: number; pending_restaurant_approvals: number; dining_transactions: number;
  payment_volume: string; total_discounts: string; fodee_revenue: string; pending_settlements: number;
  failed_payments: number;
}
