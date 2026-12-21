from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.schools import public_views, views

router = DefaultRouter()
router.register("schools", views.SchoolViewSet, basename="school")
router.register("classrooms", views.ClassroomViewSet, basename="classroom")
router.register("members", views.MemberViewSet, basename="member")
router.register("access-requests", views.AccessRequestViewSet, basename="access-request")

urlpatterns = [
    path("public/schools/", public_views.PublicSchoolSearchView.as_view(), name="public-schools"),
    path("public/access-requests/", public_views.AccessRequestCreateView.as_view(), name="public-access-request"),
    path("public/pilot-requests/", public_views.PilotRequestCreateView.as_view(), name="public-pilot-request"),
    *router.urls,
]
