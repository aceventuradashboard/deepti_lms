
from django.urls import path

from apps.billing.views import billing_views

app_name = "billing"

urlpatterns = [
    path("admin/fees/children/", billing_views.fee_student_list, name="student_list"),
    path("admin/fees/children/<int:student_pk>/", billing_views.fee_student_detail, name="student_detail"),
    path("admin/fees/subject/<int:mapping_pk>/", billing_views.fee_subject_account, name="subject_account"),
    path("receipt/<int:pk>/", billing_views.view_fee_receipt, name="receipt_view"),
    path("receipt/generated/<int:pk>/", billing_views.generated_fee_receipt, name="generated_receipt_view"),
    path("parent/fees/<int:pk>/phonepe/", billing_views.parent_start_phonepe_payment, name="phonepe_start"),
    path("parent/phonepe/<int:pk>/check/", billing_views.parent_refresh_phonepe_payment, name="phonepe_check"),
    path("phonepe/return/", billing_views.phonepe_return, name="phonepe_return"),
    path("phonepe/webhook/", billing_views.phonepe_webhook, name="phonepe_webhook"),
    path("parent/fees/", billing_views.parent_fee_tab, name="parent_fees"),
    path("parent/fees/<int:pk>/receipt/", billing_views.parent_submit_fee_receipt, name="parent_fee_receipt"),
    path(
        "admin/fees/",
        billing_views.fee_student_list,
        name="cycle_list",
    ),
    path("admin/fees/student/<int:mapping_pk>/", billing_views.mapping_fee_form, name="mapping_fee_form"),
    path(
        "admin/fees/create/",
        billing_views.create_billing_cycle,
        name="cycle_create",
    ),
    path(
        "admin/fees/<int:pk>/",
        billing_views.billing_cycle_detail,
        name="cycle_detail",
    ),
    path(
        "admin/fees/<int:pk>/generate/",
        billing_views.generate_statement_view,
        name="statement_generate",
    ),
    path(
        "admin/fees/payment/<int:pk>/verify/",
        billing_views.verify_fee_payment,
        name="payment_verify",
    ),
    path(
        "admin/fees/statement/<int:pk>/approve/",
        billing_views.approve_statement_view,
        name="statement_approve",
    ),
]
