from django.contrib import admin

from apps.finance.models import Expense, ExpenseCategory


@admin.register(ExpenseCategory)
class ExpenseCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "name_ne", "school", "is_active"]
    list_filter = ["is_active", "school"]
    search_fields = ["name", "name_ne"]


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ["spent_on", "category", "amount", "method", "paid_to", "school"]
    list_filter = ["method", "school", "category"]
    search_fields = ["paid_to", "description", "reference"]
    date_hierarchy = "spent_on"
    raw_id_fields = ["recorded_by"]
