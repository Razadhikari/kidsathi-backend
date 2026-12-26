from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.attendance import parent_views, views

router = DefaultRouter()
router.register("attendance", views.AttendanceViewSet, basename="attendance")
router.register("absences", views.AbsenceViewSet, basename="absence")

urlpatterns = [
    path("my/children/<uuid:child_id>/absences/", views.MyChildAbsencesView.as_view(), name="my-child-absences"),
    path(
        "my/children/<uuid:child_id>/absences/summary/",
        parent_views.MyChildAbsenceSummaryView.as_view(),
        name="my-child-absence-summary",
    ),
    path(
        "my/children/<uuid:child_id>/absences/<uuid:pk>/",
        parent_views.MyChildAbsenceDetailView.as_view(),
        name="my-child-absence-detail",
    ),
    path(
        "my/children/<uuid:child_id>/attendance/",
        parent_views.MyChildAttendanceView.as_view(),
        name="my-child-attendance",
    ),
    *router.urls,
]
