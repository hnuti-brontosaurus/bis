from api.frontend.filters import EventFilter, LocationFilter, UserFilter
from api.frontend.permissions import BISPermissions
from api.frontend.serializers import (
    AnnouncementSerializer,
    AttendanceListPageSerializer,
    DashboardItemSerializer,
    EventApplicationSerializer,
    EventDraftSerializer,
    EventFeedbackSerializer,
    EventPhotoSerializer,
    EventPropagationImageSerializer,
    EventRouterKwargsSerializer,
    EventSerializer,
    FinanceReceiptSerializer,
    GetAttendanceListRequestSerializer,
    GetParticipantsListRequestSerializer,
    GetUnknownUserRequestSerializer,
    GetUserByEmailRequestSerializer,
    GetUserByEmailResponseSerializer,
    InquirySerializer,
    LocationMapSerializer,
    LocationSerializer,
    OpportunitySerializer,
    QuestionSerializer,
    SimpleParticipantSerializer,
    UserRouterKwargsSerializer,
    UserSearchSerializer,
    UserSerializer,
)
from api.helpers import LightPagination, parse_request_data
from api.permissions import allowed_by
from bis.drive import get_or_create_shared_folder_url
from bis.helpers import filter_queryset_with_multiple_or_queries
from bis.models import Location, User
from common.policies import policy, policy_of
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import (
    HttpResponseForbidden,
    HttpResponseRedirect,
    JsonResponse,
)
from django.shortcuts import render
from django.utils.functional import cached_property
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from drf_spectacular.utils import OpenApiResponse, extend_schema
from event.models import (
    Event,
    EventAttendanceListPage,
    EventDraft,
    EventFinanceReceipt,
    EventPhoto,
    EventPropagationImage,
    EventRecord,
)
from feedback.models import EventFeedback, Inquiry
from login_code.models import get_unknown_user_throttle
from opportunities.models import Opportunity
from other.models import Announcement, DashboardItem
from questionnaire.models import EventApplication, Question
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.mixins import ListModelMixin
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.response import Response
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_403_FORBIDDEN,
    HTTP_404_NOT_FOUND,
    HTTP_429_TOO_MANY_REQUESTS,
)
from rest_framework.viewsets import GenericViewSet, ModelViewSet
from xlsx_export import export

safe_http_methods = [m.lower() for m in SAFE_METHODS]


class PermissionViewSetBase(ModelViewSet):
    lookup_field = "id"
    permission_classes = [IsAuthenticated, BISPermissions]
    kwargs_serializer_class = None

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if self.kwargs_serializer_class:
            self.kwargs_serializer_class(data=self.kwargs).is_valid(
                raise_exception=True
            )

    def get_queryset(self):
        queryset = super().get_queryset()
        perms = policy(self.request.user, self.serializer_class.Meta.model, "frontend")
        return perms.filter_visible(queryset)


class UserViewSet(PermissionViewSetBase):
    search_fields = User.get_search_fields()
    serializer_class = UserSerializer
    filterset_class = UserFilter
    queryset = User.objects.select_related(
        "close_person",
        "offers",
        "address",
        "address__region",
        "contact_address",
        "contact_address__region",
        "donor",
        "health_insurance_company",
        "pronoun",
    ).prefetch_related(
        "offers__programs",
        "offers__organizer_roles",
        "offers__team_roles",
        "all_emails",
        "donor__donations",
        "donor__donations__donation_source",
        "donor__variable_symbols",
        "memberships",
        "memberships__category",
        "qualifications",
        "qualification_notes",
        "qualifications__category",
        "qualifications__approved_by",
        "roles",
    )


def get_editable_event(user, event_id):
    event = get_object_or_404(Event, pk=event_id)
    if not policy(user, Event, "frontend").has_change_permission(event):
        raise PermissionDenied()
    return event


class ParticipantsViewSet(UserViewSet):
    # Simple-list events use a minimal {id, first_name, last_name, email,
    # phone} projection; other modes use the standard User shape. POST and
    # DELETE are simple-list only — full-list flows still go through the
    # event PATCH for participant changes.

    http_method_names = [*safe_http_methods, "post", "delete"]
    kwargs_serializer_class = EventRouterKwargsSerializer

    def get_serializer_class(self):
        if self._is_simple_list_event:
            return SimpleParticipantSerializer
        return super().get_serializer_class()

    def get_queryset(self):
        # Simple-list participants are filtered out of UserPolicy.visible
        # so they don't leak into the global User list; access is gated by
        # the event-edit check in initial() instead.
        if self._is_simple_list_event:
            return User.objects.filter(
                participated_in_events__event=self.kwargs["event_id"]
            )
        return (
            super()
            .get_queryset()
            .filter(participated_in_events__event=self.kwargs["event_id"])
        )

    def get_permissions(self):
        # destroy = "unlink from event M2M", not "delete User row" — the
        # event-edit check in initial() is the real gate.
        if self.action == "destroy":
            return [IsAuthenticated()]
        return super().get_permissions()

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        needs_event_check = self.action in ("create", "destroy") or (
            self._is_simple_list_event and self.action in ("list", "retrieve")
        )
        if not needs_event_check:
            return
        self.event = get_editable_event(request.user, self.kwargs["event_id"])
        if self.action in ("create", "destroy") and not self._is_simple_list_event:
            raise ValidationError(
                "Tímto endpointem lze měnit účastníky jen u akcí se "
                "zjednodušenou prezenční listinou."
            )

    @transaction.atomic
    def perform_create(self, serializer):
        user = serializer.save()
        self.event.record.participants.add(user)

    def perform_destroy(self, instance):
        self.event.record.participants.remove(instance)

    @cached_property
    def _is_simple_list_event(self):
        event_id = self.kwargs.get("event_id")
        if event_id is None:
            return False
        record_type = (
            EventRecord.objects.filter(event_id=event_id)
            .values_list("attendance_list_type", flat=True)
            .first()
        )
        return record_type == EventRecord.AttendanceListType.SIMPLE_LIST


class RegisteredViewSet(UserViewSet):
    http_method_names = safe_http_methods
    kwargs_serializer_class = EventRouterKwargsSerializer

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .filter(applications__event_registration__event=self.kwargs["event_id"])
        )


class OrganizersViewSet(UserViewSet):
    http_method_names = safe_http_methods
    kwargs_serializer_class = EventRouterKwargsSerializer

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .filter(events_where_was_organizer=self.kwargs["event_id"])
        )


class EventViewSet(PermissionViewSetBase):
    search_fields = Event.get_search_fields()
    serializer_class = EventSerializer
    filterset_class = EventFilter
    queryset = Event.objects.select_related(
        "finance",
        "finance__grant_category",
        "propagation",
        "intended_for",
        "vip_propagation",
        "registration",
        "registration__questionnaire",
        "record",
        "feedback_form",
        "category",
        "program",
    ).prefetch_related(
        "propagation__diets",
        "tags",
    )


class ParticipatedInViewSet(EventViewSet):
    http_method_names = safe_http_methods
    kwargs_serializer_class = UserRouterKwargsSerializer

    def get_queryset(self):
        return (
            super().get_queryset().filter(record__participants=self.kwargs["user_id"])
        )


class RegisteredInViewSet(EventViewSet):
    http_method_names = safe_http_methods
    kwargs_serializer_class = UserRouterKwargsSerializer

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .filter(registration__applications__user=self.kwargs["user_id"])
        )


class WhereWasOrganizerViewSet(EventViewSet):
    http_method_names = safe_http_methods
    kwargs_serializer_class = UserRouterKwargsSerializer

    def get_queryset(self):
        return super().get_queryset().filter(other_organizers=self.kwargs["user_id"])


class EventDraftViewSet(PermissionViewSetBase):
    serializer_class = EventDraftSerializer
    queryset = EventDraft.objects.all()


class DashboardItemViewSet(PermissionViewSetBase):
    serializer_class = DashboardItemSerializer
    http_method_names = safe_http_methods

    def get_queryset(self):
        return DashboardItem.get_items_for_user(self.request.user)


class AnnouncementViewSet(ListModelMixin, GenericViewSet):
    lookup_field = "id"
    permission_classes = []
    pagination_class = None
    serializer_class = AnnouncementSerializer

    def get_queryset(self):
        return policy_of(self.request, Announcement).filter_visible()


class LocationViewSet(PermissionViewSetBase):
    search_fields = Location.get_search_fields()
    serializer_class = LocationSerializer
    filterset_class = LocationFilter
    queryset = Location.objects.select_related(
        "patron",
        "contact_person",
        "region",
        "program",
        "accessibility_from_prague",
        "accessibility_from_brno",
    )

    @action(
        detail=False,
        methods=["get"],
        pagination_class=LightPagination,
        filter_backends=[],
    )
    def for_map(self, request):
        queryset = (
            self.get_queryset()
            .select_related(None)
            .exclude(gps_location__isnull=True)
            .only("id", "name", "gps_location")
        )
        page = self.paginate_queryset(queryset)
        serializer = LocationMapSerializer(page, many=True)
        return self.get_paginated_response(serializer.data)


class OpportunityViewSet(PermissionViewSetBase):
    search_fields = Opportunity.get_search_fields()
    serializer_class = OpportunitySerializer
    queryset = Opportunity.objects.select_related("category")
    kwargs_serializer_class = UserRouterKwargsSerializer

    def get_queryset(self):
        return super().get_queryset().filter(contact_person=self.kwargs["user_id"])


class EventFileViewSetBase(PermissionViewSetBase):
    kwargs_serializer_class = EventRouterKwargsSerializer

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        # BISPermissions checks create without an object, which passes any
        # organizer, and the serializer creates the event's record or finance
        if self.action == "create":
            get_editable_event(request.user, self.kwargs["event_id"])


class FinanceReceiptViewSet(EventFileViewSetBase):
    serializer_class = FinanceReceiptSerializer
    queryset = EventFinanceReceipt.objects.all()

    def get_queryset(self):
        return super().get_queryset().filter(finance__event=self.kwargs["event_id"])


class EventPropagationImageViewSet(PermissionViewSetBase):
    serializer_class = EventPropagationImageSerializer
    queryset = EventPropagationImage.objects.all()
    kwargs_serializer_class = EventRouterKwargsSerializer

    def get_queryset(self):
        return super().get_queryset().filter(propagation__event=self.kwargs["event_id"])


class EventPhotoViewSet(EventFileViewSetBase):
    serializer_class = EventPhotoSerializer
    queryset = EventPhoto.objects.all()

    def get_queryset(self):
        return super().get_queryset().filter(record__event=self.kwargs["event_id"])


class AttendanceListPageViewSet(EventFileViewSetBase):
    serializer_class = AttendanceListPageSerializer
    queryset = EventAttendanceListPage.objects.all()

    def get_queryset(self):
        return super().get_queryset().filter(record__event=self.kwargs["event_id"])


class QuestionViewSet(PermissionViewSetBase):
    serializer_class = QuestionSerializer
    queryset = Question.objects.all()
    kwargs_serializer_class = EventRouterKwargsSerializer

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .filter(questionnaire__event_registration__event=self.kwargs["event_id"])
        )


class EventApplicationViewSet(PermissionViewSetBase):
    serializer_class = EventApplicationSerializer
    queryset = EventApplication.objects.select_related(
        "close_person", "address", "pronoun"
    ).prefetch_related("answers", "answers__question")
    kwargs_serializer_class = EventRouterKwargsSerializer

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .filter(event_registration__event=self.kwargs["event_id"])
        )

    def get_permissions(self):
        if self.action == "create":
            return []
        return super().get_permissions()


class InquiryViewSet(PermissionViewSetBase):
    serializer_class = InquirySerializer
    queryset = Inquiry.objects.all()
    kwargs_serializer_class = EventRouterKwargsSerializer

    def get_queryset(self):
        return (
            super().get_queryset().filter(feedback_form__event=self.kwargs["event_id"])
        )


class EventFeedbackViewSet(PermissionViewSetBase):
    serializer_class = EventFeedbackSerializer
    queryset = EventFeedback.objects.prefetch_related("replies", "replies__inquiry")
    kwargs_serializer_class = EventRouterKwargsSerializer

    def get_queryset(self):
        return super().get_queryset().filter(event=self.kwargs["event_id"])

    def get_permissions(self):
        if self.action == "create":
            return []
        return super().get_permissions()


class UserSearchViewSet(ListModelMixin, GenericViewSet):
    lookup_field = "id"
    permission_classes = [allowed_by(User, "may_search")]
    search_fields = User.get_search_fields()
    serializer_class = UserSearchSerializer
    queryset = User.objects.select_related(
        "address",
    )


@extend_schema(
    parameters=[GetUnknownUserRequestSerializer],
    responses={
        HTTP_200_OK: UserSerializer,
        HTTP_404_NOT_FOUND: OpenApiResponse(description="Not found"),
        HTTP_429_TOO_MANY_REQUESTS: OpenApiResponse(
            description="Too many requests for first_name + "
            "last_name, try again in one day"
        ),
    },
)
@api_view(["get"])
@permission_classes([allowed_by(User, "may_search")])
@parse_request_data(GetUnknownUserRequestSerializer, "query_params")
def get_unknown_user(request, data):
    key = f"{data['first_name']}_{data['last_name']}_{request.user.id}"
    get_unknown_user_throttle.check(key)
    user = User.objects.filter(**data).first()

    if not user:
        get_unknown_user_throttle.add(key)
        raise NotFound()

    return Response(UserSerializer(instance=user, context={"request": request}).data)


@extend_schema(
    parameters=[GetAttendanceListRequestSerializer],
    responses={
        HTTP_200_OK: None,
        HTTP_404_NOT_FOUND: OpenApiResponse(description="Not found"),
        HTTP_403_FORBIDDEN: OpenApiResponse(description="Forbidden"),
    },
)
@api_view(["get"])
@permission_classes([IsAuthenticated])
@parse_request_data(GetAttendanceListRequestSerializer, "query_params")
def get_attendance_list(request, data, event_id):
    event = get_object_or_404(Event, id=event_id)
    events = Event.objects.filter(id=event_id)
    if not policy(request.user, Event, "frontend").filter_visible(events):
        return HttpResponseForbidden()
    return export.get_attendance_list(event, data["formatting"])


@extend_schema(
    parameters=[GetParticipantsListRequestSerializer],
    responses={
        HTTP_200_OK: None,
        HTTP_404_NOT_FOUND: OpenApiResponse(description="Not found"),
        HTTP_403_FORBIDDEN: OpenApiResponse(description="Forbidden"),
    },
)
@api_view(["get"])
@permission_classes([IsAuthenticated])
@parse_request_data(GetParticipantsListRequestSerializer, "query_params")
def get_participants_list(request, data, event_id):
    event = get_object_or_404(Event, id=event_id)
    events = Event.objects.filter(id=event_id)
    if not policy(request.user, Event, "frontend").filter_visible(events):
        return HttpResponseForbidden()

    return export.get_attendance_list(event, data["formatting"], True)


@extend_schema(
    responses={
        HTTP_200_OK: None,
        HTTP_404_NOT_FOUND: OpenApiResponse(description="Not found"),
        HTTP_403_FORBIDDEN: OpenApiResponse(description="Forbidden"),
    }
)
@api_view(["get"])
@permission_classes([IsAuthenticated])
def get_feedbacks(request, event_id):
    event = get_object_or_404(Event, id=event_id)
    events = Event.objects.filter(id=event_id)
    if not policy(request.user, Event, "frontend").filter_visible(events):
        return HttpResponseForbidden()

    feedbacks = EventFeedback.objects.filter(event=event)
    return export.export_to_xlsx_response(feedbacks, f"Zpětná vazba {event.name}")


@extend_schema(
    responses={
        HTTP_200_OK: None,
        HTTP_404_NOT_FOUND: OpenApiResponse(description="Not found"),
        HTTP_403_FORBIDDEN: OpenApiResponse(description="Forbidden"),
    }
)
@api_view(["get"])
@permission_classes([IsAuthenticated])
def export_files(request, event_id):
    event = get_object_or_404(Event, id=event_id)
    events = Event.objects.filter(id=event_id)
    if not policy(request.user, Event, "frontend").filter_visible(events):
        return HttpResponseForbidden()

    return export.export_files(event)


def shared_folder(request, event_uid):
    event = get_object_or_404(Event, uid=event_uid)
    if event.shared_folder_url:
        return HttpResponseRedirect(event.shared_folder_url)
    return render(request, "bis/shared_folder.html", {"event": event})


# Creating the folder takes seconds, so the page above shows a wait and asks for
# it by POST: link previews only GET the link and must not create empty folders.
@csrf_exempt
@require_POST
def create_shared_folder(request, event_uid):
    event = get_object_or_404(Event, uid=event_uid)
    url = get_or_create_shared_folder_url(event)
    if url is None:
        return JsonResponse(
            {"error": "Sdílené složky se vytvářejí pouze v produkčním prostředí."},
            status=503,
        )
    return JsonResponse({"url": url})


@login_required
@csrf_exempt
def export_users(request):
    emails = request.POST["data"].split()
    emails = [item.strip() for email in emails for item in email.split(",")]
    emails = [email.lower() for email in dict.fromkeys(emails) if email]
    ids = [email for email in emails if "@" not in email]
    emails = [email for email in emails if "@" in email]
    queries = [Q(all_emails__email__in=emails), Q(id__in=ids)]
    queryset = filter_queryset_with_multiple_or_queries(User.objects.all(), queries)
    perms = policy(request.user, User, "backend")
    queryset = perms.filter_visible(queryset)
    return export.export_to_xlsx_response(queryset, "Uživatelé")


@extend_schema(
    parameters=[GetUserByEmailRequestSerializer],
    responses={
        HTTP_200_OK: GetUserByEmailResponseSerializer,
        HTTP_404_NOT_FOUND: OpenApiResponse(description="Not found"),
    },
)
@api_view(["get"])
@permission_classes([allowed_by(User, "may_search")])
@parse_request_data(GetUserByEmailRequestSerializer, "query_params")
def get_unknown_user_by_email(request, data):
    users = User.objects.filter(all_emails__email__startswith=data["email"])
    data = {"count": users.count()}
    if data["count"] == 0:
        data["message"] = "Žádný uživatel nenalezen"
    if data["count"] == 1:
        data["message"] = "Uživatel nalezen"
        user = users.first()
        data["first_name"] = user.first_name
        data["last_name"] = user.last_name
        data["phone"] = str(user.phone)
    if data["count"] > 1:
        data["message"] = f"Nalezeno {data['count']} uživatelů, zpřesni zadaný e-mail"

    return Response(data)
