from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.core.nepali_date import BS_MONTHS_EN, BS_MONTHS_NE, bs_month_days, bs_period, to_bs, today_bs


@extend_schema(responses={200: None})
@api_view(["GET"])
def calendar_today(request):
    """Today in Nepal, in AD and BS – so the apps don't need their own Nepali calendar."""
    ad = timezone.localdate()
    year, month = today_bs()
    return Response(
        {
            "ad": ad.isoformat(),
            "bs": to_bs(ad),
            "bs_year": year,
            "bs_month": month,
            "bs_month_name": BS_MONTHS_EN[month - 1],
            "bs_month_name_ne": BS_MONTHS_NE[month - 1],
        }
    )


@extend_schema(responses={200: None})
@api_view(["GET"])
def calendar_month(request):
    """One BS month as a list of days (?bs_year=2083&bs_month=9, default this month), for calendar grids.

    weekday: 0 = Sunday … 6 = Saturday (Saturday is the weekly holiday in Nepal).
    """
    y, m = today_bs()
    try:
        year = int(request.query_params.get("bs_year") or y)
        month = int(request.query_params.get("bs_month") or m)
        if not 1 <= month <= 12:
            raise ValueError
        days = bs_month_days(year, month)
    except (ValueError, TypeError, OverflowError, KeyError, IndexError):
        raise ValidationError({"bs_month": "Not a supported Nepali month."}) from None
    return Response(
        {
            "bs_year": year,
            "bs_month": month,
            "period": bs_period(year, month),
            "period_ne": bs_period(year, month, "ne"),
            "today": timezone.localdate().isoformat(),
            "days": [
                {"bs_day": i + 1, "date": d.isoformat(), "weekday": (d.weekday() + 1) % 7} for i, d in enumerate(days)
            ],
        }
    )
