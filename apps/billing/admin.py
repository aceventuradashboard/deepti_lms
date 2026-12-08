from django.contrib import admin

from .models import FeeReceipt, FeeReceiptDetail, PaymentTransaction


class FeeReceiptDetailInline(admin.TabularInline):
    model = FeeReceiptDetail
    extra = 0
    readonly_fields = (
        "statement", "billing_period_start", "billing_period_end",
        "gross_amount", "advance_applied", "amount_paid", "description",
    )


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = ("merchant_order_id", "statement", "amount", "status", "payment_mode", "initiated_at")
    list_filter = ("status", "payment_mode")
    search_fields = ("merchant_order_id", "phonepe_order_id", "transaction_id", "statement__billing_cycle__academic_mapping__student__first_name")
    readonly_fields = ("gateway_response", "status_response", "initiated_at", "updated_at", "completed_at")


@admin.register(FeeReceipt)
class FeeReceiptAdmin(admin.ModelAdmin):
    list_display = ("receipt_number", "student", "parent", "total_amount", "payment_mode", "payment_date")
    search_fields = ("receipt_number", "student__first_name", "student__last_name", "transaction_reference")
    readonly_fields = ("receipt_number", "payment_transaction", "student", "parent", "payment_date", "total_amount", "payment_mode", "transaction_reference", "academic_year", "created_at")
    inlines = (FeeReceiptDetailInline,)
