from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.children import parent_views, views

router = DefaultRouter()
router.register("children", views.ChildViewSet, basename="child")

urlpatterns = [
    path("my/children/", views.MyChildrenView.as_view(), name="my-children"),
    path("my/children/<uuid:child_id>/profile/", parent_views.ChildProfileView.as_view(), name="my-child-profile"),
    path("my/children/<uuid:child_id>/photo/", parent_views.MyChildPhotoView.as_view(), name="my-child-photo"),
    path("my/children/<uuid:child_id>/consents/", parent_views.ConsentsView.as_view(), name="my-child-consents"),
    path(
        "my/children/<uuid:child_id>/consents/<uuid:item_id>/",
        parent_views.ConsentAnswerView.as_view(),
        name="my-child-consent-answer",
    ),
    path("my/children/<uuid:child_id>/class-list/", parent_views.ClassListView.as_view(), name="my-child-class-list"),
    path("consents/overview/", parent_views.ConsentOverviewView.as_view(), name="consent-overview"),
    *router.urls,
]
