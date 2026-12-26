"""Parent app: a child's attendance and absence history for one Nepali month."""

from datetime import timedelta

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.attendance.models import Absence, Attendance
from apps.children.parent_views import my_child
from apps.core.nepali_date import bs_period, to_bs, today_bs
from apps.finance.services import bs_month_range


def _int(value, default):
    return int(value) if value and str(value).isdigit() else default


def absence_row(ab):
    return {
        "id": str(ab.id),
        "kind": ab.kind,
        "kind_label": ab.get_kind_display(),
        "illness": ab.illness,
        "illness_label": ab.get_illness_display() if ab.illness else "",
        "start_date": ab.start_date.isoformat(),
        "end_date": ab.end_date.isoformat(),
        "start_bs": to_bs(ab.start_date),
        "end_bs": to_bs(ab.end_date),
        "days": (ab.end_date - ab.start_date).days + 1,
        "note": ab.note,
        "reported_by": ab.reported_by.full_name if ab.reported_by else "",
        "can_cancel": ab.end_date >= timezone.localdate(),
    }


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
        absences = (
            Absence.objects.filter(child=child, start_date__lte=end, end_date__gte=start)
            .select_related("reported_by")
            .order_by("-start_date")
        )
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
                "absences": [absence_row(ab) for ab in absences],
            }
        )


def school_days(start, end):
    """Days from start to end, without Saturdays (the weekly holiday in Nepal)."""
    d, days = start, 0
    while d <= end:
        if d.weekday() != 5:  # Python: Monday = 0 … Saturday = 5
            days += 1
        d += timedelta(days=1)
    return days


class MyChildAbsenceSummaryView(APIView):
    @extend_schema(parameters=[OpenApiParameter("bs_year", int)], responses={200: None})
    def get(self, request, child_id):
        """Absence days per kind in one BS year (Baisakh → Chaitra), without Saturdays."""
        child, _ = my_child(request, child_id)
        year = _int(request.query_params.get("bs_year"), today_bs()[0])
        start, _ = bs_month_range(year, 1)
        _, end = bs_month_range(year, 12)
        totals = {kind: 0 for kind, _ in Absence.Kind.choices}
        for ab in Absence.objects.filter(child=child, start_date__lte=end, end_date__gte=start):
            totals[ab.kind] += school_days(max(ab.start_date, start), min(ab.end_date, end))
        return Response({"bs_year": year, "from_bs": to_bs(start), "to_bs": to_bs(end), "totals": totals})


class MyChildAbsenceDetailView(APIView):
    @extend_schema(responses={200: None})
    def get(self, request, child_id, pk):
        """One absence with its reason (kind, illness, note)."""
        child, _ = my_child(request, child_id)
        ab = get_object_or_404(Absence.objects.select_related("reported_by"), pk=pk, child=child)
        return Response(absence_row(ab))

    @extend_schema(responses={204: None})
    def delete(self, request, child_id, pk):
        """Cancel an absence that hasn't ended yet (past absences stay as a record)."""
        child, _ = my_child(request, child_id)
        ab = get_object_or_404(Absence, pk=pk, child=child)
        if ab.end_date < timezone.localdate():
            raise ValidationError({"detail": "Past absences can't be removed. Contact the school."})
        ab.delete()
        return Response(status=204)
