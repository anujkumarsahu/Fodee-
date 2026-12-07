import { lazy, Suspense, type ReactNode } from "react";
import { createBrowserRouter, Link } from "react-router-dom";
import { Loading } from "@/components/ui";
import { ADMIN_ROLES, RESTAURANT_ROLES } from "@/store/auth";
import { RequireRole } from "./guards";
import { CustomerLayout, PortalLayout } from "./layouts";

const lazyPage = (load: () => Promise<{ default: React.ComponentType }>) => {
  const C = lazy(load);
  return <Suspense fallback={<Loading />}><C /></Suspense>;
};
const page = (n: ReactNode) => n;

const NotFound = () => (
  <div className="py-20 text-center">
    <h1 className="text-3xl">Page not found</h1>
    <p className="mt-2 text-muted">That page doesn't exist.</p>
    <Link to="/" className="btn-primary mt-6">Back to Fodee</Link>
  </div>
);

export const router = createBrowserRouter([
  {
    element: <CustomerLayout />,
    children: [
      { path: "/", element: lazyPage(() => import("@/features/customers/Home")) },
      { path: "/restaurants", element: lazyPage(() => import("@/features/customers/Restaurants")) },
      { path: "/restaurants/:slug", element: lazyPage(() => import("@/features/customers/RestaurantDetail")) },
      { path: "/offers", element: lazyPage(() => import("@/features/customers/Offers")) },
      { path: "/login", element: lazyPage(() => import("@/features/auth/Login")) },
      { path: "/forgot-password", element: lazyPage(() => import("@/features/auth/Recovery").then((m) => ({ default: m.ForgotPassword }))) },
      { path: "/reset-password", element: lazyPage(() => import("@/features/auth/Recovery").then((m) => ({ default: m.ResetPassword }))) },
      { path: "/verify-email", element: lazyPage(() => import("@/features/auth/Recovery").then((m) => ({ default: m.VerifyEmail }))) },
      { path: "/register", element: lazyPage(() => import("@/features/auth/Register")) },
      {
        element: <RequireRole roles={["customer"]} />,
        children: [
          { path: "/dining", element: lazyPage(() => import("@/features/dining/Dining")) },
          { path: "/payment/success", element: lazyPage(() => import("@/features/payments/PaymentSuccess")) },
          { path: "/pay/:token", element: lazyPage(() => import("@/features/payments/PayLink")) },
          { path: "/receipt/:id", element: lazyPage(() => import("@/features/payments/Receipt")) },
          { path: "/my-payments", element: lazyPage(() => import("@/features/payments/MyPayments")) },
          { path: "/student-verification", element: lazyPage(() => import("@/features/customers/StudentVerification")) },
          { path: "/profile", element: lazyPage(() => import("@/features/customers/Profile")) },
          { path: "/notifications", element: lazyPage(() => import("@/features/notifications/Notifications")) },
          { path: "/support", element: lazyPage(() => import("@/features/support/Support")) },
        ],
      },
      { path: "*", element: page(<NotFound />) },
    ],
  },
  {
    path: "/restaurant",
    element: <RequireRole roles={RESTAURANT_ROLES} />,
    children: [{
      element: <PortalLayout title="Restaurant portal" items={[
        { to: "/restaurant", label: "Dashboard", end: true }, { to: "/restaurant/bills", label: "Bills" },
        { to: "/restaurant/menu", label: "Menu" }, { to: "/restaurant/discounts", label: "Discounts" },
        { to: "/restaurant/settlements", label: "Settlements" }, { to: "/restaurant/marketing", label: "Free marketing" },
      ]} />,
      children: [
        { index: true, element: lazyPage(() => import("@/features/restaurants/portal/Dashboard")) },
        { path: "bills", element: lazyPage(() => import("@/features/restaurants/portal/Bills")) },
        { path: "menu", element: lazyPage(() => import("@/features/menus/MenuManager")) },
        { path: "discounts", element: lazyPage(() => import("@/features/discounts/DiscountManager")) },
        { path: "settlements", element: lazyPage(() => import("@/features/restaurants/portal/Settlements")) },
        { path: "marketing", element: lazyPage(() => import("@/features/marketing/MarketingRequests")) },
      ],
    }],
  },
  {
    path: "/admin",
    element: <RequireRole roles={ADMIN_ROLES} />,
    children: [{
      element: <PortalLayout title="Fodee admin" items={[
        { to: "/admin", label: "Dashboard", end: true }, { to: "/admin/restaurants", label: "Food joints" },
        { to: "/admin/students", label: "Students" }, { to: "/admin/commission", label: "Commission" },
        { to: "/admin/settlements", label: "Settlements" }, { to: "/admin/marketing", label: "Marketing" }, { to: "/admin/marketing-requests", label: "Marketing requests" }, { to: "/admin/finance", label: "Finance controls" },
        { to: "/admin/support", label: "Support" }, { to: "/admin/users", label: "Users" },
        { to: "/admin/cities", label: "Cities" }, { to: "/admin/audit", label: "Audit log" },
      ]} />,
      children: [
        { index: true, element: lazyPage(() => import("@/features/admin/AdminDashboard")) },
        { path: "restaurants", element: lazyPage(() => import("@/features/admin/AdminRestaurants")) },
        { path: "students", element: lazyPage(() => import("@/features/admin/AdminStudents")) },
        { path: "commission", element: lazyPage(() => import("@/features/admin/AdminCommission")) },
        { path: "settlements", element: lazyPage(() => import("@/features/admin/AdminSettlements")) },
        { path: "marketing", element: lazyPage(() => import("@/features/marketing/MarketingManager")) },
        { path: "marketing-requests", element: lazyPage(() => import("@/features/marketing/MarketingRequests")) },
        { path: "finance", element: lazyPage(() => import("@/features/admin/AdminFinanceControls")) },
        { path: "support", element: lazyPage(() => import("@/features/support/Support")) },
        { path: "users", element: lazyPage(() => import("@/features/admin/AdminUsers")) },
        { path: "cities", element: lazyPage(() => import("@/features/admin/AdminCities")) },
        { path: "audit", element: lazyPage(() => import("@/features/admin/AdminAuditLog")) },
      ],
    }],
  },
]);
