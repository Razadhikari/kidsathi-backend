from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.notifications.models import Notification
from apps.notifications.serializers import MarkReadSerializer, NotificationSerializer
from apps.notifications.services import mark_read, unread_count

LIST_LIMIT = 100


class MyNotificationsView(generics.ListAPIView):
    """My latest notifications (newest first, at most 100)."""

    serializer_class = NotificationSerializer
    pagination_class = None

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Notification.objects.none()
        return Notification.objects.filter(user=self.request.user).select_related("child")[:LIST_LIMIT]


class UnreadCountView(APIView):
    @extend_schema(responses={200: None})
    def get(self, request):
        """How many unread notifications I have (for the red badge)."""
        return Response({"count": unread_count(request.user)})


class MarkReadView(APIView):
    @extend_schema(request=MarkReadSerializer, responses={200: None})
    def post(self, request):
        """Mark notifications read: {"ids": [...]} for some, or {} for all."""
        s = MarkReadSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        marked = mark_read(request.user, s.validated_data.get("ids"))
        return Response({"marked": marked, "count": unread_count(request.user)})
