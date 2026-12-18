from dataclasses import dataclass
from datetime import timedelta

from administration_units.models import AdministrationUnit
from bis.admin_filters import sees_donors, visible_donor_stats
from bis.models import Location, Membership, User, UserClosePerson
from django.db.models import Count, Exists, OuterRef, Prefetch, Subquery, Value
from django.db.models.functions import Coalesce
from donations.models import Donation, Donor, Pledge, annotate_donation_stats
from event.models import (
    Event,
    EventFinance,
    EventPropagation,
    EventRecord,
    EventRegistration,
    VIPEventPropagation,
)
from feedback.models import EventFeedback, Inquiry
from nest_boxes.models import NestBox
from opportunities.models import OfferedHelp
from questionnaire.models import EventApplication, Question
from rest_framework.fields import (
    BooleanField,
    CharField,
    DateField,
    FloatField,
    IntegerField,
    ListField,
    ReadOnlyField,
    SerializerMethodField,
)
from rest_framework.relations import StringRelatedField
from rest_framework.serializers import ModelSerializer


class OfferedHelpExportSerializer(ModelSerializer):
    programs = StringRelatedField(many=True)
    organizer_roles = StringRelatedField(many=True)
    team_roles = StringRelatedField(many=True)

    class Meta:
        model = OfferedHelp
        fields = (
            "programs",
            "organizer_roles",
            "additional_organizer_role",
            "team_roles",
            "additional_team_role",
            "info",
        )


class ClosePersonExportSerializer(ModelSerializer):
    class Meta:
        model = UserClosePerson
        fields = (
            "first_name",
            "last_name",
            "phone",
            "email",
        )


@dataclass(frozen=True)
class ExportSection:
    label: str
    fields: tuple[str, ...]
    select_related: tuple[str, ...] = ()
    prefetch_related: tuple[str, ...] = ()
    # A section that needs the viewer to know which rows it may show is
    # exported only when someone picks it, never by default.
    needs_viewer: bool = False


class SectionedExportSerializer(ModelSerializer):
    """An export whose columns come in sections the person exporting picks.
    The fields outside `sections` are always exported."""

    sections: dict[str, ExportSection] = {}
    select_related: tuple[str, ...] = ()
    prefetch_related: tuple[str, ...] = ()

    @classmethod
    def default_sections(cls):
        return [slug for slug, s in cls.sections.items() if not s.needs_viewer]

    @classmethod
    def available_sections(cls, request):
        return list(cls.sections)

    @classmethod
    def export_context(cls, request, model_admin, sections):
        return {"sections": {cls: sections}}

    @classmethod
    def chosen_sections(cls, context):
        # Keyed by class, so that a serializer nested in another's export
        # keeps its defaults.
        return (context or {}).get("sections", {}).get(cls, cls.default_sections())

    @classmethod
    def get_related(cls, queryset, context=None):
        sections = [cls.sections[slug] for slug in cls.chosen_sections(context)]
        return queryset.select_related(
            *cls.select_related, *(f for s in sections for f in s.select_related)
        ).prefetch_related(
            *cls.prefetch_related, *(f for s in sections for f in s.prefetch_related)
        )

    def get_fields(self):
        chosen = self.chosen_sections(self.context)
        left_out = {
            field
            for slug, section in self.sections.items()
            if slug not in chosen
            for field in section.fields
        }
        return {k: v for k, v in super().get_fields().items() if k not in left_out}


class UserDonorExportSerializer(ModelSerializer):
    company = StringRelatedField(label="Firma")
    variable_symbols = StringRelatedField(many=True)
    regional_center_support = StringRelatedField()
    basic_section_support = StringRelatedField()
    has_active_recurrent_donation = ReadOnlyField(label="Pravidelný dárce")
    donations_sum = IntegerField(label="Suma darů")
    first_donation = DateField(label="První dar")
    last_donation = DateField(label="Poslední dar")
    donation_sources = ListField(label="Zdroje darů")

    class Meta:
        model = Donor
        fields = (
            "date_joined",
            "company",
            "regional_center_support",
            "basic_section_support",
            "has_active_recurrent_donation",
            "donations_sum",
            "first_donation",
            "last_donation",
            "donation_sources",
            "variable_symbols",
            "formal_vokativ",
            "is_public",
            "do_not_send_donation_confirmation",
            "fundraisers_note",
        )


class UserExportSerializer(SectionedExportSerializer):
    roles = StringRelatedField(label="Role", many=True)
    get_name = ReadOnlyField(label="Celé jméno")
    age = ReadOnlyField(label="Věk")
    address = StringRelatedField(label="Adresa")
    contact_address = StringRelatedField(label="Kontaktí adresa")
    offers = OfferedHelpExportSerializer()
    pronoun = StringRelatedField(label="Oslovení")
    all_emails = StringRelatedField(label="Všechny e-maily", many=True)
    qualifications = StringRelatedField(label="Kvalifikace", many=True)
    memberships = StringRelatedField(label="Členství", many=True)
    eyca_card = StringRelatedField(label="EYCA")
    close_person = ClosePersonExportSerializer()
    is_donor = SerializerMethodField(label="Je dárce?")
    donor = UserDonorExportSerializer(source="visible_donor")

    select_related = ("pronoun",)
    prefetch_related = ("roles",)
    sections = {
        "addresses": ExportSection(
            "Adresy a další e-maily",
            ("address", "contact_address", "all_emails"),
            select_related=("address", "contact_address"),
            prefetch_related=("all_emails",),
        ),
        "memberships": ExportSection(
            "Členství a kvalifikace",
            ("memberships", "qualifications", "eyca_card"),
            select_related=("eyca_card",),
            prefetch_related=(
                "qualifications__category",
                "memberships__administration_unit",
                "memberships__category",
            ),
        ),
        "communication": ExportSection(
            "Komunikace",
            (
                "subscription_status",
                "do_not_call",
                "do_not_solicit",
                "do_not_send_after_event_email",
            ),
        ),
        "health": ExportSection(
            "Zdravotní údaje",
            ("health_insurance_company", "health_issues", "behaviour_issues"),
            select_related=("health_insurance_company",),
        ),
        "close_person": ExportSection(
            "Blízká osoba", ("close_person",), select_related=("close_person",)
        ),
        "offers": ExportSection(
            "Nabízená pomoc",
            ("offers",),
            select_related=("offers",),
            prefetch_related=(
                "offers__programs",
                "offers__organizer_roles",
                "offers__team_roles",
            ),
        ),
        "donor": ExportSection(
            "Dárce a dary", ("is_donor", "donor"), needs_viewer=True
        ),
    }

    @classmethod
    def available_sections(cls, request):
        sections = super().available_sections(request)
        if not sees_donors(request.user):
            sections.remove("donor")
        return sections

    @classmethod
    def export_context(cls, request, model_admin, sections):
        context = super().export_context(request, model_admin, sections)
        if "donor" in sections:
            # Built here, while the request is at hand: the sums follow the
            # user list's donation filters.
            context["donors"] = (
                visible_donor_stats(request, model_admin)
                .select_related(
                    "company", "regional_center_support", "basic_section_support"
                )
                .prefetch_related("variable_symbols")
            )
        return context

    @classmethod
    def get_related(cls, queryset, context=None):
        queryset = super().get_related(queryset, context)
        if "donor" in cls.chosen_sections(context):
            queryset = queryset.prefetch_related(
                Prefetch("donor", context["donors"], to_attr="visible_donor")
            )
        return queryset

    class Meta:
        model = User

        fields = (
            "id",
            "first_name",
            "last_name",
            "get_name",
            "nickname",
            "vokativ",
            "birthday",
            "age",
            "phone",
            "email",
            "address",
            "contact_address",
            "all_emails",
            "qualifications",
            "memberships",
            "eyca_card",
            "health_insurance_company",
            "health_issues",
            "behaviour_issues",
            "date_joined",
            "roles",
            "subscription_status",
            "do_not_call",
            "do_not_solicit",
            "do_not_send_after_event_email",
            "pronoun",
            "close_person",
            "offers",
            "is_donor",
            "donor",
        )

    def get_is_donor(self, instance):
        return instance.visible_donor is not None


class BaseDonorExportSerializer(ModelSerializer):
    user = UserExportSerializer()
    variable_symbols = StringRelatedField(many=True)
    regional_center_support = StringRelatedField()
    basic_section_support = StringRelatedField()

    has_recurrent_donation = ReadOnlyField(label="Pravidelný dárce")

    @staticmethod
    def get_related(queryset):
        recurrent_pledges = Pledge.objects.filter(
            donor=OuterRef("pk"), is_recurrent=True, recurrent_state="collecting"
        )

        queryset = queryset.annotate(has_recurrent_donation=Exists(recurrent_pledges))

        return queryset.select_related(
            "regional_center_support",
            "basic_section_support",
            "user__address",
            "user__contact_address",
            "user__offers",
            "user__health_insurance_company",
            "user__pronoun",
            "user__eyca_card",
            "user__close_person",
        ).prefetch_related(
            "variable_symbols",
            "user__roles",
            "user__all_emails",
            "user__qualifications__category",
            "user__memberships",
            "user__memberships__administration_unit",
            "user__memberships__category",
            "user__offers__programs",
            "user__offers__organizer_roles",
            "user__offers__team_roles",
        )

    class Meta:
        model = Donor
        fields = (
            "user",
            "is_public",
            "has_recurrent_donation",
            "date_joined",
            "regional_center_support",
            "basic_section_support",
            "variable_symbols",
        )


class DonorExportSerializer(BaseDonorExportSerializer):
    donations_sum = IntegerField()
    first_donation = DateField()
    last_donation = DateField()
    donation_sources = ListField()

    class Meta(BaseDonorExportSerializer.Meta):
        model = Donor
        fields = (
            *BaseDonorExportSerializer.Meta.fields,
            "donations_sum",
            "first_donation",
            "last_donation",
            "donation_sources",
        )

    @staticmethod
    def get_related(queryset):
        return annotate_donation_stats(BaseDonorExportSerializer.get_related(queryset))


class MembershipExportSerializer(ModelSerializer):
    user = UserExportSerializer()
    category = StringRelatedField(label="Typ")
    administration_unit = StringRelatedField(label="Organizační jednotka")

    @staticmethod
    def get_related(queryset):
        return queryset.select_related(
            "category",
            "administration_unit",
            "user__address",
            "user__contact_address",
            "user__offers",
            "user__health_insurance_company",
            "user__pronoun",
            "user__eyca_card",
            "user__close_person",
        ).prefetch_related(
            "user__roles",
            "user__all_emails",
            "user__qualifications__category",
            "user__memberships",
            "user__memberships__administration_unit",
            "user__memberships__category",
            "user__offers__programs",
            "user__offers__organizer_roles",
            "user__offers__team_roles",
        )

    class Meta:
        model = Membership
        fields = (
            "category",
            "year",
            "administration_unit",
            "user",
        )


class EventLocationExportSerializer(ModelSerializer):
    region = StringRelatedField(label="Kraj")

    class Meta:
        model = Location
        fields = (
            "is_traditional",
            "region",
        )


class FinanceExportSerializer(ModelSerializer):
    grant_category = StringRelatedField(label="Typ grantu")

    class Meta:
        model = EventFinance
        fields = (
            "bank_account_number",
            "grant_category",
            "grant_amount",
            "total_event_cost",
        )


class PropagationExportSerializer(ModelSerializer):
    diets = StringRelatedField(label="Možnosti stravování", many=True)

    class Meta:
        model = EventPropagation
        fields = (
            "is_shown_on_web",
            "minimum_age",
            "maximum_age",
            "cost",
            "diets",
            "working_hours",
            "working_days",
        )


class VIPPropagationExportSerializer(ModelSerializer):
    class Meta:
        model = VIPEventPropagation
        fields = (
            "goals_of_event",
            "program",
            "short_invitation_text",
            "rover_propagation",
        )


class RegistrationExportSerializer(ModelSerializer):
    class Meta:
        model = EventRegistration
        fields = (
            "is_registration_required",
            "alternative_registration_link",
            "is_event_full",
        )


class RecordExportSerializer(ModelSerializer):
    get_participants_count = ReadOnlyField(label="Počet účastníků")
    get_young_participants_count = ReadOnlyField(label="Z toho účastníků do 26 let")
    get_young_percentage = ReadOnlyField(label="% účastníků do 26 let")

    has_participants_list = SerializerMethodField(label="Má prezenčku")
    has_photos = SerializerMethodField(label="Má fotky")
    get_attendance_list_type_display = ReadOnlyField(label="Typ prezenční listiny")

    class Meta:
        model = EventRecord
        fields = (
            "get_attendance_list_type_display",
            "has_participants_list",
            "has_photos",
            "get_participants_count",
            "get_young_participants_count",
            "get_young_percentage",
            "total_hours_worked",
            "comment_on_work_done",
        )

    def get_has_participants_list(self, instance):
        return instance.attendance_list_pages.exists()

    def get_has_photos(self, instance):
        return instance.photos.exists()


class EventExportSerializer(ModelSerializer):
    group = StringRelatedField(label="Druh akce")
    category = StringRelatedField(label="Typ akce")
    tags = StringRelatedField(label="Štítky akce", many=True)
    program = StringRelatedField(label="Program")
    intended_for = StringRelatedField(label="Pro koho")
    administration_units = StringRelatedField(label="Organizováno", many=True)
    main_organizer = StringRelatedField(label="Hlavní org")
    other_organizers = StringRelatedField(label="Orgové", many=True)
    cooks = StringRelatedField(label="Kuchařstvo", many=True)
    is_volunteering = ReadOnlyField(label="S dobrovolnickou prací")
    get_date = ReadOnlyField(label="Datum konání")

    location = EventLocationExportSerializer()
    finance = FinanceExportSerializer()
    propagation = PropagationExportSerializer()
    vip_propagation = VIPPropagationExportSerializer()
    registration = RegistrationExportSerializer()
    record = RecordExportSerializer()
    location_name = SerializerMethodField(label="Místo konání")
    has_feedback = SerializerMethodField(label="Má zpětnou vazbu")

    @staticmethod
    def get_related(queryset):
        return (
            queryset.select_related(
                "location",
                "location__program",
                "location__accessibility_from_prague",
                "location__accessibility_from_brno",
                "location__region",
                "group",
                "category",
                "program",
                "main_organizer",
                "finance",
                "finance__grant_category",
                "propagation",
                "vip_propagation",
                "intended_for",
                "registration",
            )
            .prefetch_related(
                Prefetch(
                    "record",
                    EventRecord.objects.annotate(**EventRecord.participant_counts()),
                ),
                "administration_units",
                "other_organizers",
                "cooks",
                "propagation__diets",
                "tags",
            )
            .annotate(
                _has_feedback=Exists(EventFeedback.objects.filter(event=OuterRef("pk")))
            )
        )

    class Meta:
        model = Event

        fields = (
            "name",
            "start",
            "start_time",
            "end",
            "location_name",
            "record",
            "group",
            "category",
            "tags",
            "program",
            "location",
            "is_canceled",
            "is_closed",
            "is_archived",
            "get_date",
            "duration",
            "number_of_sub_events",
            "online_link",
            "is_volunteering",
            "intended_for",
            "administration_units",
            "main_organizer",
            "other_organizers",
            "cooks",
            "is_attendance_list_required",
            "organizers_note",
            "finance",
            "propagation",
            "vip_propagation",
            "registration",
            "has_feedback",
        )

    def get_location_name(self, instance):
        return instance.location.name

    def get_has_feedback(self, instance):
        return instance._has_feedback


class DonationExportSerializer(ModelSerializer):
    donor = BaseDonorExportSerializer()
    donation_source = StringRelatedField()

    donor_has_recurrent_donation = ReadOnlyField(label="Pravidelný dárce")

    @staticmethod
    def get_related(queryset):
        recurrent_pledges = Pledge.objects.filter(
            donor=OuterRef("donor"), is_recurrent=True, recurrent_state="collecting"
        )

        queryset = queryset.annotate(
            donor_has_recurrent_donation=Exists(recurrent_pledges)
        )

        return queryset.select_related(
            "donation_source",
            "donor__regional_center_support",
            "donor__basic_section_support",
            "donor__user__address",
            "donor__user__contact_address",
            "donor__user__offers",
            "donor__user__health_insurance_company",
            "donor__user__pronoun",
            "donor__user__eyca_card",
            "donor__user__close_person",
        ).prefetch_related(
            "donor__variable_symbols",
            "donor__user__roles",
            "donor__user__all_emails",
            "donor__user__qualifications__category",
            "donor__user__memberships",
            "donor__user__memberships__administration_unit",
            "donor__user__memberships__category",
            "donor__user__offers__programs",
            "donor__user__offers__organizer_roles",
            "donor__user__offers__team_roles",
        )

    class Meta:
        model = Donation
        fields = (
            "donated_at",
            "amount",
            "donation_source",
            "info",
            "donor",
            "donor_has_recurrent_donation",
        )


class AdministrationUnitExportSerializer(ModelSerializer):
    category = StringRelatedField()
    chairman = StringRelatedField()
    vice_chairman = StringRelatedField()
    manager = StringRelatedField()
    address = StringRelatedField(label="Adresa")
    contact_address = StringRelatedField(label="Kontaktí adresa")

    @staticmethod
    def get_related(queryset):
        return queryset.select_related(
            "category",
            "chairman",
            "vice_chairman",
            "manager",
            "address",
            "contact_address",
        )

    class Meta:
        model = AdministrationUnit
        fields = (
            "id",
            "name",
            "abbreviation",
            "description",
            "is_for_kids",
            "phone",
            "email",
            "www",
            "facebook",
            "instagram",
            "ic",
            "bank_account_number",
            "data_box",
            "custom_statues",
            "gps_location",
            "existed_since",
            "existed_till",
            "category",
            "address",
            "contact_address",
            "chairman",
            "vice_chairman",
            "manager",
        )


class EventApplicationClosePersonExportSerializer(ModelSerializer):
    class Meta:
        model = UserClosePerson
        fields = (
            "first_name",
            "last_name",
            "phone",
            "email",
        )


class EventApplicationExportSerializer(ModelSerializer):
    close_person = EventApplicationClosePersonExportSerializer()
    address = StringRelatedField(label="Adresa")
    pronoun = StringRelatedField(label="Oslovení")
    state = SerializerMethodField(label="Stav přihlášky")

    @staticmethod
    def get_related(queryset):
        return queryset.select_related(
            "pronoun",
            "close_person",
            "address",
        ).prefetch_related(
            "answers",
        )

    class Meta:
        model = EventApplication
        fields = (
            "state",
            "is_child_application",
            "first_name",
            "last_name",
            "nickname",
            "phone",
            "email",
            "birthday",
            "health_issues",
            "pronoun",
            "created_at",
            "applicant_note",
            "paid_for",
            "close_person",
            "address",
        )

    def get_state(self, instance):
        return dict(instance.states)[instance.state]

    def to_representation(self, instance):
        result = super().to_representation(instance)
        for answer in instance.answers.all():
            result[str(answer.question.id)] = answer.answer
        return result

    def get_extra_fields(self, queryset):
        questions = Question.objects.filter(
            questionnaire__event_registration=queryset.first().event_registration
        )
        for question in questions:
            yield str(question.id), question.question


class EventFeedbackExportSerializer(ModelSerializer):
    event = StringRelatedField(label="Akce")
    event_count_till_this__stat = IntegerField(label="Kolikátá má akce?")
    event_count_past_year__stat = IntegerField(
        label="Kolikátá má akce za poslední rok?"
    )
    user_region__stat = CharField(label="Kraj účastníka")

    @staticmethod
    def get_related(queryset):
        event_count_till_this = (
            Event.objects.filter(
                record__participants__all_emails__email=OuterRef("email"),
                end__lte=OuterRef("event__end"),
            )
            .values("record__participants__id")
            .annotate(count=Count("id"))
            .values("count")
        )
        event_count_past_year = (
            Event.objects.filter(
                record__participants__all_emails__email=OuterRef("email"),
                end__lte=OuterRef("event__end"),
                end__gte=OuterRef("event__end") - timedelta(days=365),
            )
            .values("record__participants__id")
            .annotate(count=Count("id"))
            .values("count")
        )
        return (
            (
                queryset.select_related("event")
                .prefetch_related("replies")
                .order_by("event", "id")
            )
            .annotate(
                event_count_till_this__stat=Coalesce(
                    Subquery(event_count_till_this), Value(0)
                )
            )
            .annotate(
                event_count_past_year__stat=Coalesce(
                    Subquery(event_count_past_year), Value(0)
                )
            )
            .annotate(
                user_region__stat=Subquery(
                    User.objects.filter(all_emails__email=OuterRef("email")).values(
                        "address__region__name"
                    )
                )
            )
        )

    class Meta:
        model = EventFeedback
        fields = (
            "event_id",
            "event",
            "event_count_till_this__stat",
            "event_count_past_year__stat",
            "user_region__stat",
            "name",
            "email",
            "created_at",
        )

    @staticmethod
    def inquiry_key(inquiry):
        return inquiry.slug or inquiry.id

    def to_representation(self, instance):
        result = super().to_representation(instance)
        for reply in instance.replies.all():
            key = self.inquiry_key(reply.inquiry)
            result[f"{key}"] = reply.reply
            result[f"{key}__stat"] = reply.value
        return result

    def get_extra_fields(self, queryset):
        self._hidden_first_sheet_keys = set()
        inquiries = Inquiry.objects.filter(
            feedback_form__event__feedbacks__in=queryset
        ).distinct()
        keys = set()
        for inquiry in inquiries:
            key = self.inquiry_key(inquiry)
            if key not in keys:
                keys.add(key)
                yield f"{key}", inquiry.inquiry
                yield f"{key}__stat", "Hodnota"
                if inquiry.data.get("type") != "scale":
                    self._hidden_first_sheet_keys.add(f"{key}__stat")


class LocationExportSerializer(ModelSerializer):
    program = StringRelatedField()
    accessibility_from_prague = StringRelatedField()
    accessibility_from_brno = StringRelatedField()
    region = StringRelatedField()
    contact_person = StringRelatedField()
    patron = StringRelatedField()

    @staticmethod
    def get_related(queryset):
        return queryset.select_related(
            "program",
            "accessibility_from_prague",
            "accessibility_from_brno",
            "region",
            "contact_person",
            "patron",
        )

    class Meta:
        model = Location
        fields = (
            "name",
            "description",
            "address",
            "gps_location",
            "is_traditional",
            "for_beginners",
            "is_full",
            "is_unexplored",
            "program",
            "accessibility_from_prague",
            "accessibility_from_brno",
            "volunteering_work",
            "volunteering_work_done",
            "volunteering_work_goals",
            "options_around",
            "facilities",
            "web",
            "region",
            "contact_person",
            "patron",
        )


def nest_box_label(name):
    return NestBox._meta.get_field(name).verbose_name


def nest_box_display(name):
    return CharField(source=f"get_{name}_display", label=nest_box_label(name))


class NestBoxExportSerializer(ModelSerializer):
    area = StringRelatedField(label=nest_box_label("area"))
    type = StringRelatedField(label=nest_box_label("type"))
    end_reason = StringRelatedField(label=nest_box_label("end_reason"))
    status = nest_box_display("status")
    hole_shape = nest_box_display("hole_shape")
    opening = nest_box_display("opening")
    material = nest_box_display("material")
    latitude = FloatField(source="location.y", label="Zeměpisná šířka")
    longitude = FloatField(source="location.x", label="Zeměpisná délka")
    last_checked_on = DateField(label="Poslední potvrzená kontrola")
    is_verified = BooleanField(label="Ověřena?")

    @staticmethod
    def get_related(queryset):
        return queryset.select_related("area", "type", "end_reason")

    class Meta:
        model = NestBox
        fields = (
            "id",
            "area",
            "name",
            "previous_names",
            "status",
            "latitude",
            "longitude",
            "elevation",
            "type",
            "hole_shape",
            "hole_size",
            "opening",
            "material",
            "note",
            "installed_on",
            "ended_on",
            "end_reason",
            "is_verified",
            "closest_distance",
            "closest_same_type_distance",
            "last_checked_on",
        )
