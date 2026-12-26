"""Parent app: a child's attendance and absence history for one Nepali month."""

from datetime import timedelta

from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.attendance.models import Absence, Attendance
from apps.children.parent_views import my_child
from apps.core.nepali_date import bs_period, to_bs, today_bs
from apps.finance.services import bs_month_range


def _int(value, default):
    return int(value) if value and str(value).isdigit() else default


def _clock(dt):
    return timezone.localtime(dt).strftime("%H:%M") if dt else None


class MyChildAttendanceView(APIView):
    @extend_schema(
        parameters=[OpenApiParameter("bs_year", int), OpenApiParameter("bs_month", int)],
        responses={200: None},
    )
    def get(self, request, child_id):
        """Days at school (drop-off / pick-up times) and reported absences in one BS month (default: this month)."""
        child, _ = my_child(request, child_id)
        y, m = today_bs()
        year, month = _int(request.query_params.get("bs_year"), y), _int(request.query_params.get("bs_month"), m)
        start, end = bs_month_range(year, month)

        days = [
            {
                "date": a.date.isoformat(),
                "date_bs": to_bs(a.date),
                "check_in": _clock(a.check_in_at),
                "check_out": _clock(a.check_out_at),
            }
            for a in Attendance.objects.filter(child=child, date__range=(start, end)).order_by("-date")
            if a.check_in_at
        ]
        absences = Absence.objects.filter(child=child, start_date__lte=end, end_date__gte=start).order_by("-start_date")
        absent_days = set()
        for ab in absences:
            d = max(ab.start_date, start)
            while d <= min(ab.end_date, end):
                absent_days.add(d)
                d += timedelta(days=1)

        return Response(
            {
                "bs_year": year,
                "bs_month": month,
                "period": bs_period(year, month),
                "period_ne": bs_period(year, month, "ne"),
                "days_present": len(days),
                "days_absent": len(absent_days),
                "days": days,
                "absences": [
                    {
                        "id": str(ab.id),
                        "kind": ab.kind,
                        "kind_label": ab.get_kind_display(),
                        "start_bs": to_bs(ab.start_date),
                        "end_bs": to_bs(ab.end_date),
                        "note": ab.note,
                    }
                    for ab in absences
                ],
            }
        )
