"""Endpoints the app uses BEFORE login: find a school, ask to join it. Rate-limited per IP address."""

import hmac

from django.conf import settings
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import permissions, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.schools.models import School
from apps.schools.serializers import (
    AccessRequestCreateSerializer,
    PilotRequestCreateSerializer,
    PublicSchoolSerializer,
)
from apps.schools.services import create_access_request, create_pilot_request

SENT = "Your request was sent to the school. They will check it and contact you."


class PublicSchoolSearchView(APIView):
    """Search active schools by name (at least 3 letters, at most 10 results)."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public"

    @extend_schema(
        parameters=[OpenApiParameter("q", str, description="Part of the school's name, at least 3 letters")],
        responses=PublicSchoolSerializer(many=True),
    )
    def get(self, request):
        q = request.query_params.get("q", "").strip()
        if len(q) < 3:
            return Response([])
        schools = School.objects.filter(is_active=True, name__icontains=q) | School.objects.filter(
            is_active=True, name_ne__icontains=q
        )
        return Response(PublicSchoolSerializer(schools.distinct().order_by("name")[:10], many=True).data)


class AccessRequestCreateView(APIView):
    """A parent whose number isn't registered asks the school for access.

    Always gives the same answer, so nobody can use it to find out which numbers are registered.
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "access_request"

    @extend_schema(request=AccessRequestCreateSerializer, responses={201: dict})
    def post(self, request):
        s = AccessRequestCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = s.validated_data
        school = School.objects.filter(pk=data.pop("school"), is_active=True).first()
        if school is None:
            raise ValidationError({"school": "School not found."})
        create_access_request(school=school, **data)
        return Response({"detail": SENT}, status=status.HTTP_201_CREATED)


class PilotRequestCreateView(APIView):
    """A school books a free KidSathi pilot from the SyntaxEdge website.

    The website's server forwards the form here. If PILOT_API_KEY is set, the request must carry it
    in the X-Pilot-Key header, so only our website can post.
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "pilot"

    @extend_schema(request=PilotRequestCreateSerializer, responses={201: dict})
    def post(self, request):
        key = settings.PILOT_API_KEY
        if key and not hmac.compare_digest(request.headers.get("X-Pilot-Key", ""), key):
            raise PermissionDenied("Not allowed.")
        s = PilotRequestCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        req = create_pilot_request(**s.validated_data)
        return Response(
            {"id": str(req.id), "detail": "Thank you! We will call you soon."}, status=status.HTTP_201_CREATED
        )
