from django.db.models import ProtectedError
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.billing.views import FinancePermission, int_param, uuid_param
from apps.core.nepali_date import today_bs
from apps.core.tenancy import get_request_school
from apps.core.views import SchoolScopedViewSet
from apps.finance.models import Expense, ExpenseCategory
from apps.finance.serializers import ExpenseCategorySerializer, ExpenseSerializer, FeeReminderSerializer
from apps.finance.services import (
    bs_month_range,
    dues_by_child,
    ensure_default_categories,
    fiscal_year_of,
    month_summary,
    send_fee_reminders,
    year_report,
)

MONTH_PARAMS = [
    OpenApiParameter("bs_year", int, description="Nepali year, e.g. 2083 (default: this month)"),
    OpenApiParameter("bs_month", int, description="1 = Baisakh … 12 = Chaitra"),
]


def month_params(request):
    year, month = today_bs()
    return int_param(request, "bs_year") or year, int_param(request, "bs_month") or month


class ExpenseCategoryViewSet(SchoolScopedViewSet):
    """Admins/accountants: expense categories (a starter list is created on first use)."""

    queryset = ExpenseCategory.objects.all()
    serializer_class = ExpenseCategorySerializer
    permission_classes = [FinancePermission]
    pagination_class = None

    def list(self, request, *args, **kwargs):
        ensure_default_categories(self.school)
        return super().list(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response(
                {"detail": "This category has expenses. Turn it off instead of deleting it."},
                status=status.HTTP_400_BAD_REQUEST,
            )


class ExpenseViewSet(SchoolScopedViewSet):
    """Admins/accountants: money the school spent. Filters: ?bs_year=&bs_month= ?category= ?method="""

    queryset = Expense.objects.select_related("category", "recorded_by")
    serializer_class = ExpenseSerializer
    permission_classes = [FinancePermission]

    def get_queryset(self):
        qs = super().get_queryset()
        if getattr(self, "swagger_fake_view", False) or self.action != "list":
            return qs
        params = self.request.query_params
        if params.get("bs_year") or params.get("bs_month"):
            start, end = bs_month_range(*month_params(self.request))
            qs = qs.filter(spent_on__range=(start, end))
        category = uuid_param(self.request, "category")
        if category:
            qs = qs.filter(category_id=category)
        if params.get("method"):
            qs = qs.filter(method=params["method"])
        return qs

    def perform_create(self, serializer):
        serializer.save(school=self.school, recorded_by=self.request.user)


class FinanceView(APIView):
    permission_classes = [FinancePermission]
    uses_school_header = True

    @property
    def school(self):
        return get_request_school(self.request)[0]


class MonthSummaryView(FinanceView):
    @extend_schema(parameters=MONTH_PARAMS, responses={200: None})
    def get(self, request):
        """One Nepali month: fees collected (by method), expenses (by category), profit/loss, dues."""
        return Response(month_summary(self.school, *month_params(request)))


class YearReportView(FinanceView):
    @extend_schema(
        parameters=[OpenApiParameter("fiscal_year", int, description="e.g. 2083 for 2083/84 (default: current)")],
        responses={200: None},
    )
    def get(self, request):
        """Income vs expenses for each month of a fiscal year (Shrawan → Asar)."""
        fy = int_param(request, "fiscal_year") or fiscal_year_of(*today_bs())
        if not 2000 <= fy <= 2200:
            raise ValidationError({"fiscal_year": "Use a Nepali year like 2083."})
        return Response(year_report(self.school, fy))


class DuesView(FinanceView):
    @extend_schema(parameters=[OpenApiParameter("classroom", str)], responses={200: None})
    def get(self, request):
        """Children with unpaid fees, biggest amount first. Filter: ?classroom=<id>"""
        return Response(dues_by_child(self.school, uuid_param(request, "classroom")))


class FeeReminderView(FinanceView):
    @extend_schema(request=FeeReminderSerializer, responses={200: None})
    def post(self, request):
        """SMS a fee reminder to each child's main guardian (max once a day per child)."""
        s = FeeReminderSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(send_fee_reminders(self.school, s.validated_data["children"]))
