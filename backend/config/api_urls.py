from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.billing.api import BillViewSet, shared_bill
from apps.customers.api import StudentVerificationViewSet
from apps.dining.api import QRCodeViewSet, TableViewSet, scan
from apps.discounts.api import DiscountRuleViewSet, offers
from apps.locations.api import CityViewSet
from apps.marketing.api import BlogViewSet, CampaignViewSet, MarketingRequestViewSet, MediaAssetViewSet
from apps.menus.api import MenuCategoryViewSet, MenuItemViewSet
from apps.notifications.api import NotificationViewSet
from apps.payments.api import DisputeViewSet, PaymentViewSet, RefundApprovalViewSet, reconcile, webhook
from apps.restaurants.api import BranchViewSet, RestaurantViewSet, StaffViewSet
from apps.reviews.api import ReviewViewSet
from apps.settlements.api import ServiceChargeRuleViewSet, SettlementBatchViewSet, SettlementDetailViewSet, summary
from apps.support.api import TicketViewSet
from apps.system.accounts import (
    ChangePasswordView,
    ForgotPasswordView,
    ResendVerificationView,
    ResetPasswordView,
    VerifyEmailView,
)
from apps.system.api import AuditLogViewSet, DashboardView, MeView, RegisterView, UserAdminViewSet, health, ping
from apps.system.auth import LoginView, LogoutView, RefreshView

router = DefaultRouter()
router.register("marketing/requests", MarketingRequestViewSet, basename="marketing-request")
router.register("locations/cities", CityViewSet, basename="city")
router.register("restaurants/branches", BranchViewSet, basename="branch")
router.register("restaurants/staff", StaffViewSet, basename="staff")
router.register("restaurants", RestaurantViewSet, basename="restaurant")
router.register("menu/categories", MenuCategoryViewSet, basename="menu-category")
router.register("menu/items", MenuItemViewSet, basename="menu-item")
router.register("discounts/rules", DiscountRuleViewSet, basename="discount-rule")
router.register("students/verifications", StudentVerificationViewSet, basename="student-verification")
router.register("dining/tables", TableViewSet, basename="table")
router.register("dining/qr-codes", QRCodeViewSet, basename="qr-code")
router.register("billing/bills", BillViewSet, basename="bill")
router.register("payments", PaymentViewSet, basename="payment")
router.register("admin/refunds", RefundApprovalViewSet, basename="refund-approval")
router.register("admin/disputes", DisputeViewSet, basename="dispute")
router.register("settlements/details", SettlementDetailViewSet, basename="settlement-detail")
router.register("settlements/batches", SettlementBatchViewSet, basename="settlement-batch")
router.register("settlements/service-charge-rules", ServiceChargeRuleViewSet, basename="service-charge-rule")
router.register("marketing/media", MediaAssetViewSet, basename="media")
router.register("marketing/campaigns", CampaignViewSet, basename="campaign")
router.register("marketing/blog", BlogViewSet, basename="blog")
router.register("support/tickets", TicketViewSet, basename="ticket")
router.register("reviews", ReviewViewSet, basename="review")
router.register("notifications", NotificationViewSet, basename="notification")
router.register("admin/users", UserAdminViewSet, basename="admin-user")
router.register("admin/audit-logs", AuditLogViewSet, basename="audit-log")

urlpatterns = [
    path("health/", health, name="health"),
    path("ping/", ping, name="ping"),
    path("auth/register/", RegisterView.as_view(), name="register"),
    path("auth/token/", LoginView.as_view(), name="token"),
    path("auth/token/refresh/", RefreshView.as_view(), name="token-refresh"),
    path("auth/logout/", LogoutView.as_view(), name="logout"),
    path("billing/shared/<str:token>/", shared_bill, name="bill-shared"),
    path("auth/me/", MeView.as_view(), name="me"),
    path("auth/password/forgot/", ForgotPasswordView.as_view(), name="password-forgot"),
    path("auth/password/reset/", ResetPasswordView.as_view(), name="password-reset"),
    path("auth/password/change/", ChangePasswordView.as_view(), name="password-change"),
    path("auth/email/verify/", VerifyEmailView.as_view(), name="email-verify"),
    path("auth/email/resend/", ResendVerificationView.as_view(), name="email-resend"),
    path("discounts/offers/", offers, name="offers"),
    path("dining/scan/", scan, name="scan"),
    path("settlements/summary/", summary, name="settlement-summary"),
    path("admin/dashboard/", DashboardView.as_view(), name="dashboard"),
    path("payments/webhooks/<str:provider>/", webhook, name="payment-webhook"),
    path("payments/reconcile/", reconcile, name="payment-reconcile"),
] + router.urls
