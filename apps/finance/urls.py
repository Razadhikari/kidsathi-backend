from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.finance import views

router = DefaultRouter()
router.register("expense-categories", views.ExpenseCategoryViewSet, basename="expense-category")
router.register("expenses", views.ExpenseViewSet, basename="expense")

urlpatterns = [
    path("finance/summary/", views.MonthSummaryView.as_view(), name="finance-summary"),
    path("finance/year/", views.YearReportView.as_view(), name="finance-year"),
    path("finance/dues/", views.DuesView.as_view(), name="finance-dues"),
    path("finance/dues/remind/", views.FeeReminderView.as_view(), name="finance-dues-remind"),
    *router.urls,
]
