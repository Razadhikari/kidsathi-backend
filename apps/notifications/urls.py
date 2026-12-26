from django.urls import path

from apps.notifications import views

urlpatterns = [
    path("my/notifications/", views.MyNotificationsView.as_view(), name="my-notifications"),
    path("my/notifications/unread-count/", views.UnreadCountView.as_view(), name="my-notifications-unread"),
    path("my/notifications/read/", views.MarkReadView.as_view(), name="my-notifications-read"),
]
