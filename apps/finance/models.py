from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from apps.billing.models import MONEY, Payment
from apps.core.models import SchoolScopedModel


class ExpenseCategory(SchoolScopedModel):
    """What the school spends money on, e.g. Salaries / तलब. Each school gets a starter list."""

    name = models.CharField(max_length=80)
    name_ne = models.CharField("Name in Nepali", max_length=80, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "expense categories"
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="unique_expense_category_name")]

    def __str__(self):
        return self.name


class Expense(SchoolScopedModel):
    """Money the school paid out. The date is stored in AD; reports group it by Nepali (BS) month."""

    category = models.ForeignKey(ExpenseCategory, on_delete=models.PROTECT, related_name="expenses")
    amount = models.DecimalField(validators=[MinValueValidator(Decimal("0.01"))], **MONEY)
    spent_on = models.DateField()
    method = models.CharField(max_length=12, choices=Payment.Method.choices, default=Payment.Method.CASH)
    paid_to = models.CharField(max_length=150, blank=True, help_text="Person or shop that was paid")
    description = models.CharField(max_length=255, blank=True)
    reference = models.CharField(max_length=100, blank=True, help_text="Bill number, cheque number, transaction id …")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-spent_on", "-created_at"]
        indexes = [models.Index(fields=["school", "spent_on"], name="expense_school_date")]

    def __str__(self):
        return f"{self.category} {self.amount} ({self.spent_on})"
