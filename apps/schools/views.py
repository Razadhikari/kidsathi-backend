from drf_spectacular.utils import extend_schema
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import MethodNotAllowed, PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.core.permissions import SCHOOL_ADMIN, STAFF_ROLES, school_roles
from apps.core.tenancy import get_request_school
from apps.core.views import SchoolScopedViewSet
from apps.schools.models import AccessRequest, Classroom, Membership, School
from apps.schools.serializers import (
    AccessRequestSerializer,
    ApproveAccessSerializer,
    ClassroomSerializer,
    InviteMemberSerializer,
    MemberSerializer,
    SchoolSerializer,
)
from apps.schools.services import (
    AccessRequestError,
    approve_access_request,
    invite_member,
    reject_access_request,
)


class SchoolViewSet(viewsets.ModelViewSet):
    """Schools I belong to. Only the platform team creates/deletes schools; school admins edit their own."""

    serializer_class = SchoolSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.is_superuser:
            return School.objects.all()
        return School.objects.filter(memberships__user=user, memberships__is_active=True, is_active=True).distinct()

    def perform_create(self, serializer):
        if not self.request.user.is_superuser:
            raise PermissionDenied("Only the KidSathi team can add schools.")
        serializer.save()

    def perform_update(self, serializer):
        school = serializer.instance
        user = self.request.user
        is_admin = Membership.objects.filter(
            user=user, school=school, role=Membership.Role.SCHOOL_ADMIN, is_active=True
        ).exists()
        if not (is_admin or user.is_superuser):
            raise PermissionDenied("Only school admins can edit school details.")
        serializer.save()

    def perform_destroy(self, instance):
        if not self.request.user.is_superuser:
            raise PermissionDenied("Only the KidSathi team can remove schools.")
        instance.is_active = False
        instance.save(update_fields=["is_active"])


class ClassroomViewSet(SchoolScopedViewSet):
    queryset = Classroom.objects.prefetch_related("guides")
    serializer_class = ClassroomSerializer
    permission_classes = [school_roles(read=STAFF_ROLES, write={SCHOOL_ADMIN})]


class MemberViewSet(mixins.ListModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """People in the current school. Admins invite and deactivate members."""

    uses_school_header = True
    serializer_class = MemberSerializer
    permission_classes = [school_roles(read={SCHOOL_ADMIN}, write={SCHOOL_ADMIN})]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Membership.objects.none()
        school, _ = get_request_school(self.request)
        qs = Membership.objects.filter(school=school).select_related("user")
        role = self.request.query_params.get("role")
        return qs.filter(role=role) if role else qs

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])

    @action(detail=False, methods=["post"])
    def invite(self, request):
        school, _ = get_request_school(request)
        s = InviteMemberSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        membership = invite_member(school=school, **s.validated_data)
        return Response(MemberSerializer(membership).data, status=status.HTTP_201_CREATED)


class AccessRequestViewSet(SchoolScopedViewSet):
    """Parents asking to join this school. Admins approve (choosing the child) or reject."""

    queryset = AccessRequest.objects.select_related("handled_by")
    serializer_class = AccessRequestSerializer
    permission_classes = [school_roles(read={SCHOOL_ADMIN}, write={SCHOOL_ADMIN})]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        qs = super().get_queryset()
        wanted = self.request.query_params.get("status")
        return qs.filter(status=wanted) if wanted in AccessRequest.Status.values else qs

    def create(self, request, *args, **kwargs):
        raise MethodNotAllowed("POST", detail="Parents send requests from the app.")

    @extend_schema(request=ApproveAccessSerializer, responses=AccessRequestSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        from apps.children.models import Child

        obj = self.get_object()
        s = ApproveAccessSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        child = Child.objects.filter(pk=s.validated_data["child"], school=self.school, is_active=True).first()
        if child is None:
            raise ValidationError({"child": "Child not found in this school."})
        try:
            obj = approve_access_request(
                request_obj=obj,
                child=child,
                relation=s.validated_data["relation"],
                is_primary=s.validated_data["is_primary"],
                approved_by=request.user,
            )
        except AccessRequestError as err:
            return Response({"detail": str(err)}, status=status.HTTP_409_CONFLICT)
        return Response(AccessRequestSerializer(obj).data)

    @extend_schema(request=None, responses=AccessRequestSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        try:
            obj = reject_access_request(request_obj=self.get_object(), rejected_by=request.user)
        except AccessRequestError as err:
            return Response({"detail": str(err)}, status=status.HTTP_409_CONFLICT)
        return Response(AccessRequestSerializer(obj).data)
