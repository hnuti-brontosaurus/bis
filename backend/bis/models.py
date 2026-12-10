import datetime
from datetime import date, timedelta
from functools import cached_property
from os.path import basename
from uuid import uuid4

from administration_units.models import AdministrationUnit, BrontosaurusMovement
from bis.admin_helpers import get_admin_edit_url
from bis.email_validation import validate_email
from bis.helpers import (
    SearchMixin,
    filter_queryset_with_multiple_or_queries,
    is_validation_paused,
    paused_validation,
    permission_cache,
)
from categories.models import (
    HealthInsuranceCompany,
    LocationAccessibilityCategory,
    LocationProgramCategory,
    MembershipCategory,
    PronounCategory,
    QualificationCategory,
    RoleCategory,
)
from common.abstract_models import BaseAddress, BaseContact
from common.thumbnails import ThumbnailImageField
from dateutil.relativedelta import relativedelta
from dateutil.utils import today
from django.apps import apps
from django.contrib import admin, messages
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import UserManager
from django.contrib.gis.db import models as m
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import CASCADE, PROTECT, Index, Q, UniqueConstraint
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.safestring import mark_safe
from django.utils.timezone import now
from phonenumber_field.modelfields import PhoneNumberField
from translation.translate import translate_model


@translate_model
class Location(SearchMixin, m.Model):
    name = m.CharField(max_length=63)
    description = m.TextField(blank=True)
    address = m.CharField(max_length=255, blank=True)
    gps_location = m.PointField(null=True)

    is_traditional = m.BooleanField(default=False)
    for_beginners = m.BooleanField(default=False)
    is_full = m.BooleanField(default=False)
    is_unexplored = m.BooleanField(default=False)

    program = m.ForeignKey(
        LocationProgramCategory, on_delete=PROTECT, null=True, blank=True
    )
    accessibility_from_prague = m.ForeignKey(
        LocationAccessibilityCategory,
        on_delete=PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    accessibility_from_brno = m.ForeignKey(
        LocationAccessibilityCategory,
        on_delete=PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )

    volunteering_work = m.TextField(blank=True)
    volunteering_work_done = m.TextField(blank=True)
    volunteering_work_goals = m.TextField(blank=True)
    options_around = m.TextField(blank=True)
    facilities = m.TextField(blank=True)

    web = m.URLField(blank=True)
    region = m.ForeignKey(
        "regions.Region",
        related_name="locations",
        on_delete=PROTECT,
        null=True,
        editable=False,
    )

    _import_id = m.CharField(max_length=15, default="")
    _search_field = m.CharField(max_length=1024, blank=True)
    search_fields = ["name", "description"]

    class Meta:
        ordering = ("name",)
        indexes = [Index(fields=["name"])]

    def __str__(self):
        return self.name

    @permission_cache
    def has_edit_permission(self, user):
        return not user.is_member_only

    @admin.display(description="Akce na lokalitě")
    def get_events(self):
        return mark_safe(", ".join(get_admin_edit_url(e) for e in self.events.all()))

    @classmethod
    @transaction.atomic
    def merge(cls, queryset, to_last):
        with paused_validation():
            queryset = list(queryset.order_by("name"))
            assert len(queryset) > 1, "Je třeba vybrat dvě a více lokalit"
            if to_last:
                first, rest = queryset[-1], queryset[:-1]
            else:
                first, rest = queryset[0], queryset[1:]
            for other in rest:
                for field in first._meta.fields:
                    if field.name in ["id", "_import_id", "_search_field"]:
                        continue

                    elif field.name in [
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
                    ]:
                        if not getattr(first, field.name) and getattr(
                            other, field.name
                        ):
                            setattr(first, field.name, getattr(other, field.name))

                    else:
                        raise RuntimeError(
                            f"field {field.name} not checked, database was updated, merge is outdated"
                        )

                for relation in first._meta.related_objects:
                    if relation.name in ["contact_person", "patron"]:
                        if not hasattr(first, relation.name) and hasattr(
                            other, relation.name
                        ):
                            obj = getattr(other, relation.name)
                            obj.location = first
                            obj.save()

                    elif relation.name == "photos":
                        duplicates = other.photos.filter(
                            photo__in=first.photos.values("photo")
                        )
                        # A normal delete would make django_cleanup remove the
                        # file, which the kept photo still uses
                        duplicates._raw_delete(duplicates.db)
                        other.photos.update(location=first)

                    elif isinstance(relation, (m.ManyToOneRel, m.OneToOneRel)):
                        for obj in relation.field.model.objects.filter(
                            **{relation.field.name: other}
                        ):
                            setattr(obj, relation.field.name, first)
                            obj.save()

                    elif isinstance(relation, m.ManyToManyRel):
                        for obj in relation.field.model.objects.filter(
                            **{relation.field.name: other}
                        ):
                            getattr(obj, relation.field.name).add(first)
                            getattr(obj, relation.field.name).remove(other)

                    else:
                        raise RuntimeError("should not happen :)")

            first.save()
            [item.delete() for item in rest]

        return first


@translate_model
class LocationPhoto(m.Model):
    location = m.ForeignKey(Location, on_delete=CASCADE, related_name="photos")
    photo = ThumbnailImageField(upload_to="location_photos")

    @admin.display(description="Náhled")
    def photo_tag(self):
        return mark_safe(
            f'<img style="max-height: 10rem; max-width: 20rem" src="{self.photo.url}" />'
        )

    class Meta:
        ordering = ("id",)
        constraints = [
            UniqueConstraint(fields=["location", "photo"], name="location_photo_unique")
        ]

    def __str__(self):
        return basename(self.photo.name)

    @permission_cache
    def has_edit_permission(self, user):
        return self.location.has_edit_permission(user)


@translate_model
class LocationContactPerson(BaseContact):
    location = m.OneToOneField(
        Location, on_delete=CASCADE, related_name="contact_person"
    )

    @permission_cache
    def has_edit_permission(self, user):
        return self.location.has_edit_permission(user)


@translate_model
class LocationPatron(BaseContact):
    location = m.OneToOneField(Location, on_delete=CASCADE, related_name="patron")

    @permission_cache
    def has_edit_permission(self, user):
        return self.location.has_edit_permission(user)


@translate_model
class User(SearchMixin, AbstractBaseUser):
    USERNAME_FIELD = "email"

    id = m.UUIDField(
        primary_key=True,
        verbose_name="ID",
        default=uuid4,
        auto_created=True,
        editable=False,
    )
    _search_id = m.UUIDField(default=uuid4, auto_created=True, editable=False)
    _search_field = m.CharField(max_length=1024, blank=True)
    search_fields = [
        "all_emails__email",
        "phone",
        "first_name",
        "last_name",
        "nickname",
        "birth_name",
    ]

    first_name = m.CharField(max_length=63)
    last_name = m.CharField(max_length=63)
    nickname = m.CharField(max_length=63, blank=True)
    birth_name = m.CharField(max_length=63, blank=True)
    phone = PhoneNumberField(blank=True)
    email = m.EmailField(unique=True, blank=True, null=True)
    birthday = m.DateField(null=True)
    photo = ThumbnailImageField(upload_to="user_photos", blank=True)

    class SubscriptionStatus(m.IntegerChoices):
        SUBSCRIBED = 1, "Odebírá"
        UNSUBSCRIBED = 2, "Neodebírá"
        HARD_BOUNCE = 4, "Nedoručitelný"

    subscription_status = m.IntegerField(
        choices=SubscriptionStatus.choices,
        default=SubscriptionStatus.SUBSCRIBED,
    )
    do_not_call = m.BooleanField(default=False)
    do_not_solicit = m.BooleanField(default=False)
    do_not_send_after_event_email = m.BooleanField(default=False)

    health_insurance_company = m.ForeignKey(
        HealthInsuranceCompany,
        related_name="users",
        on_delete=PROTECT,
        null=True,
        blank=True,
    )
    health_issues = m.TextField(blank=True)
    pronoun = m.ForeignKey(
        PronounCategory,
        on_delete=PROTECT,
        null=True,
        blank=True,
        related_name="users",
    )
    behaviour_issues = m.TextField(blank=True)

    is_active = m.BooleanField(default=True)
    date_joined = m.DateField(default=datetime.date.today)
    last_after_event_email = m.DateField(blank=True, null=True)
    is_contact_information_verified = m.BooleanField(default=False)
    office_workers_note = m.TextField(blank=True)
    is_bot = m.BooleanField(
        default=False,
        help_text="Účet bez člověka a bez schránky: přes MCP vidí data bez ohledu "
        "na role a exporty musí posílat na e-mail někoho, kdo vidí vše.",
    )
    sees_personal_data_over_mcp = m.BooleanField(
        default=False,
        help_text="Jména, kontakty, data narození, adresy a poznámky. Jen pro LLM "
        "se smlouvou o zpracování osobních údajů. Zdravotní údaje přes MCP "
        "nevidí nikdo.",
    )

    _import_id = m.CharField(max_length=255, default="")
    _str = m.CharField(max_length=255)
    roles = m.ManyToManyField(RoleCategory, related_name="users")
    vokativ = m.CharField(max_length=63, blank=True)

    objects = UserManager()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._original_subscription_status = self.subscription_status

    @cached_property
    def _role_slugs(self):
        return set(self.roles.values_list("slug", flat=True))

    @cached_property
    def is_director(self):
        return "director" in self._role_slugs

    @cached_property
    def is_admin(self):
        return "admin" in self._role_slugs

    @cached_property
    def is_office_worker(self):
        return "office_worker" in self._role_slugs

    @cached_property
    def is_auditor(self):
        return "auditor" in self._role_slugs

    @cached_property
    def is_executive(self):
        return "executive" in self._role_slugs

    @cached_property
    def is_education_member(self):
        return "education_member" in self._role_slugs

    @cached_property
    def is_board_member(self):
        return "board_member" in self._role_slugs

    @cached_property
    def is_chairman(self):
        return "chairman" in self._role_slugs

    @cached_property
    def is_vice_chairman(self):
        return "vice_chairman" in self._role_slugs

    @cached_property
    def is_manager(self):
        return "manager" in self._role_slugs

    @cached_property
    def is_main_organizer(self):
        return "main_organizer" in self._role_slugs

    @cached_property
    def is_organizer(self):
        return "organizer" in self._role_slugs

    @cached_property
    def is_qualified_organizer(self):
        return "qualified_organizer" in self._role_slugs

    @cached_property
    def is_fundraiser(self):
        return "fundraiser" in self._role_slugs

    @cached_property
    def is_nest_box_manager(self):
        return "nest_box_manager" in self._role_slugs

    @cached_property
    def is_gamebook_editor(self):
        return "gamebook_editor" in self._role_slugs

    @cached_property
    def is_member_only(self):
        return not self._role_slugs

    @cached_property
    def is_chef(self):
        return hasattr(self, "chef")

    @cached_property
    def is_editor(self):
        """A cookbook editor. The bots are too, but writing needs a chef profile."""
        return self.is_bot or (self.is_chef and self.chef.is_editor)

    @cached_property
    def can_see_all(self):
        return (
            self.is_superuser
            or self.is_office_worker
            or self.is_auditor
            or self.is_executive
            or self.is_fundraiser
        )

    @cached_property
    def is_staff(self):
        return (
            self.is_superuser
            or self.is_office_worker
            or self.is_auditor
            or self.is_executive
            or self.is_education_member
            or self.is_board_member
            or self.is_fundraiser
        )

    @cached_property
    def is_superuser(self):
        return self.is_director or self.is_admin

    @cached_property
    def can_save_without_validation(self):
        return self.is_superuser

    def has_perm(self, perm, obj=None):
        return True

    def has_module_perms(self, app_label):
        if self.can_see_all or self.is_board_member:
            return True

        if self.is_education_member:
            return app_label in ["categories", "bis", "regions", "other"]

        return False

    @property
    def is_anonymous(self):
        return False

    @property
    def is_authenticated(self):
        return True

    @property
    def age(self):
        if self.birthday:
            return relativedelta(now().date(), self.birthday).years

    class Meta:
        ordering = "last_name", "first_name"
        indexes = [Index(fields=["last_name", "first_name"])]
        constraints = [
            UniqueConstraint(
                fields=["first_name", "last_name", "birthday"],
                name="unique_user_name_birthday",
            )
        ]

    def __str__(self):
        return self._str

    @classmethod
    def get(cls, *, email=None, first_name=None, last_name=None, birthday=None):
        if email:
            email = email.lower()
            return cls.objects.filter(all_emails__email=email).first()

        if first_name and last_name and birthday:
            return cls.objects.filter(
                first_name=first_name, last_name=last_name, birthday=birthday
            ).first()

    def clean(self):
        super().clean()

        if self.email:
            self.email = self.email.lower()
            validate_email(self.email)
            user_email = UserEmail.objects.filter(email=self.email).first()
            if user_email and user_email.user != self:
                raise ValidationError(
                    f"Cannot set e-mail {self.email} for user {self}, another user with "
                    f"this email already exists"
                )

    def save(self, *args, **kwargs):
        self.email = self.email or None
        if not is_validation_paused():
            self.clean()
        super().save(*args, **kwargs)

    @transaction.atomic
    def merge_with(self, other):
        assert other != self
        with paused_validation():
            for field in self._meta.fields:
                if field.name in [
                    "id",
                    "password",
                    "_import_id",
                    "is_active",
                    "last_login",
                    "_str",
                    "roles",
                    "email",
                    "_search_id",
                    "_search_field",
                    "vokativ",
                    "is_bot",
                    "sees_personal_data_over_mcp",
                    "do_not_call",
                    "do_not_solicit",
                    "do_not_send_after_event_email",
                ]:
                    continue

                elif field.name in [
                    "date_joined",
                ]:
                    if getattr(other, field.name) < getattr(self, field.name):
                        setattr(self, field.name, getattr(other, field.name))

                elif field.name in [
                    "first_name",
                    "last_name",
                    "nickname",
                    "birth_name",
                    "phone",
                    "birthday",
                    "close_person",
                    "health_insurance_company",
                    "health_issues",
                    "behaviour_issues",
                    "pronoun",
                    "subscription_status",
                    "office_workers_note",
                    "last_after_event_email",
                    "is_contact_information_verified",
                ]:
                    if not getattr(self, field.name) and getattr(other, field.name):
                        setattr(self, field.name, getattr(other, field.name))

                elif field.name == "photo":
                    # django_cleanup deletes other's file once other is deleted,
                    # so sharing its name would leave self with a missing photo.
                    if not self.photo and other.photo:
                        self.photo.save(
                            basename(other.photo.name), other.photo.file, save=False
                        )

                else:
                    raise RuntimeError(
                        f"field {field.name} not checked, database was updated, merge is outdated"
                    )

            for relation in self._meta.related_objects:
                if relation.name in ["auth_token", "duplicates", "other_duplicates"]:
                    continue

                elif relation.name in ["address", "contact_address"]:
                    if not hasattr(self, relation.name) and hasattr(
                        other, relation.name
                    ):
                        obj = getattr(other, relation.name)
                        obj.user = self
                        obj.save()

                elif relation.name == "donor":
                    if hasattr(other, relation.name):
                        if not hasattr(self, relation.name):
                            obj = getattr(other, relation.name)
                            obj.user = self
                            obj.save()
                        else:
                            self.donor.merge_with(other.donor)

                elif relation.name == "all_emails":
                    max_order = max(
                        [email.order for email in self.all_emails.all()] + [0]
                    )
                    for i, obj in enumerate(list(UserEmail.objects.filter(user=other))):
                        obj.delete()
                        UserEmail.objects.create(
                            email=obj.email, user=self, order=max_order + i + 1
                        )

                elif isinstance(relation, (m.ManyToOneRel, m.OneToOneRel)):
                    for obj in relation.field.model.objects.filter(
                        **{relation.field.name: other}
                    ):
                        setattr(obj, relation.field.name, self)
                        obj.save()

                elif isinstance(relation, m.ManyToManyRel):
                    for obj in relation.field.model.objects.filter(
                        **{relation.field.name: other}
                    ):
                        getattr(obj, relation.field.name).add(self)
                        getattr(obj, relation.field.name).remove(other)

                else:
                    raise RuntimeError("should not happen :)")

            other.delete()
            self.save()

    @admin.display(description="Uživatel")
    def get_name(self, show_nickname=True):
        name = f"{self.first_name} {self.last_name}".strip()
        if self.nickname and show_nickname:
            name = f"{self.nickname} ({name})" if name else self.nickname

        if not name.strip():
            return f"{self.email}"

        return name

    def get_extended_name(self):
        _str = [self.get_name()]
        if hasattr(self, "address") and self.address.city:
            _str.append(self.address.city)
        if self.age is not None:
            _str.append(f"{self.age} let")
        return ", ".join(_str)

    def get_short_name(self):  # for admin
        return self.get_name()

    def get_proper_name(self):
        """Get a nicely looking and identifiable name"""
        return f"{self.get_name(show_nickname=False)}, {self.email}"

    @admin.display(description="E-mailové adresy")
    def get_all_emails(self):
        emails = [e.email for e in self.all_emails.all()]
        emails.append(
            f'<a target="_blank" href="/profil/{self.id}/upravit">Změnit e-mail přes org. BIS</a>'
        )
        return mark_safe("<br>".join(emails))

    @admin.display(description="Aktivní kvalifikace")
    def get_qualifications(self, to_date=None):
        if to_date is None:
            to_date = timezone.now().date()
        if (self.age or 0) < 15:
            return []
        return [
            q
            for q in self.qualifications.all()
            if q.valid_since <= to_date <= q.valid_till
        ]

    @admin.display(description="Aktivní členství")
    def get_memberships(self):
        return [m for m in self.memberships.all() if m.year == timezone.now().year]

    @admin.display(description="Zorganizované akce")
    def get_events_where_was_organizer(self):
        return mark_safe(
            ", ".join(
                get_admin_edit_url(e) for e in self.events_where_was_organizer.all()
            )
        )

    @admin.display(description="Akce, kde byl účastníkem")
    def get_participated_in_events(self):
        return mark_safe(
            ", ".join(
                get_admin_edit_url(e.event) for e in self.participated_in_events.all()
            )
        )

    @classmethod
    def filter_queryset(cls, queryset, perm):
        if perm.user.is_education_member:
            return queryset

        queries = [Q(id=perm.user.id)]  # me

        # Simple-list participations don't count toward "I see this user
        # because they participated in an event of mine" — the minimal
        # users created by the simple-list flow stay scoped to that
        # event's participants endpoint, not the global User list.
        full_list = "full-list"

        if perm.source != "backend":
            if perm.user.is_organizer:
                queries += [
                    # lidi kolem akci, kde perm.user byl organizer
                    Q(
                        participated_in_events__event__other_organizers=perm.user,
                        participated_in_events__attendance_list_type=full_list,
                    ),
                    Q(events_where_was_organizer__other_organizers=perm.user),
                    Q(
                        applications__event_registration__event__other_organizers=perm.user
                    ),
                ]

        if perm.user.is_board_member:
            queries += [
                # lidi kolem akci od clanku kde perm.user je board member
                Q(
                    participated_in_events__event__administration_units__board_members=perm.user,
                    participated_in_events__attendance_list_type=full_list,
                ),
                Q(
                    events_where_was_organizer__administration_units__board_members=perm.user
                ),
                Q(
                    applications__event_registration__event__administration_units__board_members=perm.user
                ),
                # clenove meho clanku
                Q(memberships__administration_unit__board_members=perm.user),
            ]
            if perm.source == "backend":
                # The donor list was folded into the user list, so the donors
                # the viewer sees bring their users along.
                queries += [
                    Q(donor__regional_center_support__board_members=perm.user),
                    Q(donor__basic_section_support__board_members=perm.user),
                ]
        return filter_queryset_with_multiple_or_queries(queryset, queries)

    @permission_cache
    def has_edit_permission(self, user):
        if self == user:
            return True
        if Membership.objects.filter(
            user=self, administration_unit__board_members=user
        ).count():
            return True

        events = []
        events += apps.get_model("bis", "Event").objects.filter(
            registration__applications__user=self
        )
        events += apps.get_model("bis", "Event").objects.filter(
            record__participants=self
        )
        events += self.events_where_was_organizer.all()
        for event in events:
            if event.has_edit_permission(user, ignore_archived=True):
                return True

    def update_roles(self):
        roles = []

        try:
            brontosaurus_movement = BrontosaurusMovement.get()
        except BrontosaurusMovement.DoesNotExist:
            return

        if self in [
            brontosaurus_movement.director,
            brontosaurus_movement.finance_director,
        ]:
            roles += ["director"]
        if self in brontosaurus_movement.bis_administrators.all():
            roles += ["admin"]
        if self in brontosaurus_movement.office_workers.all():
            roles += ["office_worker"]
        if self in brontosaurus_movement.audit_committee.all():
            roles += ["auditor"]
        if self in brontosaurus_movement.executive_committee.all():
            roles += ["executive"]
        if self in brontosaurus_movement.education_members.all():
            roles += ["education_member"]
        if self in brontosaurus_movement.fundraisers.all():
            roles += ["fundraiser"]
        if self in brontosaurus_movement.nest_box_managers.all():
            roles += ["nest_box_manager"]
        if self in brontosaurus_movement.gamebook_editors.all():
            roles += ["gamebook_editor"]
        if self.chairman_of.exists():
            roles += ["chairman"]
        if self.vice_chairman_of.exists():
            roles += ["vice_chairman"]
        if self.manager_of.exists():
            roles += ["manager"]
        if self.administration_units.exists():
            roles += ["board_member", "organizer"]
        if self.events_where_was_as_main_organizer.exists():
            roles += ["main_organizer"]
        if self.events_where_was_organizer.exists():
            roles += ["organizer"]
        if self.get_qualifications():
            roles += ["qualified_organizer", "organizer"]

        roles = set(roles)
        if roles != set(self.roles.values_list("slug", flat=True)):
            roles = RoleCategory.objects.filter(slug__in=roles)
            self.roles.set(roles)


@translate_model
class UserEmail(m.Model):
    user = m.ForeignKey(User, related_name="all_emails", on_delete=CASCADE)
    email = m.EmailField(unique=True)
    order = m.PositiveSmallIntegerField(default=0)

    def save(
        self, force_insert=False, force_update=False, using=None, update_fields=None
    ):
        self.email = self.email.lower()
        super().save(force_insert, force_update, using, update_fields)

    class Meta:
        ordering = ("order",)

    def __str__(self):
        return self.email


@translate_model
class UserAddress(BaseAddress):
    user = m.OneToOneField(User, on_delete=CASCADE, related_name="address")


@translate_model
class UserContactAddress(BaseAddress):
    user = m.OneToOneField(User, on_delete=CASCADE, related_name="contact_address")


@translate_model
class UserClosePerson(BaseContact):
    user = m.OneToOneField(User, on_delete=CASCADE, related_name="close_person")


@translate_model
class EYCACard(m.Model):
    user = m.OneToOneField(User, on_delete=CASCADE, related_name="eyca_card")
    number = m.CharField(max_length=63)
    submitted_for_creation = m.BooleanField(default=False)
    sent_to_user = m.BooleanField(default=False)
    valid_till = m.DateField(blank=True)

    def __str__(self):
        return f"EYCA {self.number}"


def this_year():
    return datetime.date.today().year


@translate_model
class Membership(m.Model):
    user = m.ForeignKey(User, on_delete=PROTECT, related_name="memberships")
    category = m.ForeignKey(
        MembershipCategory, on_delete=PROTECT, related_name="memberships"
    )
    administration_unit = m.ForeignKey(
        AdministrationUnit, on_delete=PROTECT, related_name="memberships"
    )
    year = m.PositiveIntegerField(default=this_year)

    _year = m.DateField()
    _import_id = m.CharField(max_length=15, default="")

    class Meta:
        ordering = ("-year", "user__last_name", "user__first_name")
        indexes = [Index(fields=["year"]), Index(fields=["_year"])]

    def __str__(self):
        return f"Člen {self.administration_unit} {self.category}, {self.year}"

    @property
    @admin.display(description="Cena")
    def price(self):
        return self.price_for(self.year, self.category.slug)

    @staticmethod
    def price_for(year, category_slug):
        if year >= 2024:
            return {
                "family": 450,
                "family_member": 50,
                "kid": 250,
                "student": 200,
                "adult": 450,
                "member_elsewhere": 0,
            }[category_slug]

        if year >= 2014:
            return {
                "family": 350,
                "family_member": 25,
                "kid": 150,
                "student": 100,
                "adult": 350,
                "member_elsewhere": 0,
            }[category_slug]

        return 0

    @classmethod
    def do_extend_for(cls, user, slug, administration_unit):
        if slug == "extend":
            previous = Membership.objects.filter(
                user=user,
                administration_unit=administration_unit,
            ).first()
            assert previous, (
                f"Nelze prodloužit členství pro {user}, neb ještě nebyl členem {administration_unit}"
            )

            slug = previous.category.slug
            if slug in ["kid", "student", "adult"]:
                slug = "individual"

        if slug == "individual":
            slug = MembershipCategory.get_individual(user.birthday)

            assert slug, (
                f"Nelze nastavit individuální členství pro {user}, neb není znám jeho/její věk"
            )

        Membership.objects.update_or_create(
            user=user,
            administration_unit=administration_unit,
            year=datetime.date.today().year,
            defaults=dict(category=MembershipCategory.objects.get(slug=slug)),
        )

    @classmethod
    def extend_for(cls, request, user, category_slug, administration_unit):
        try:
            cls.do_extend_for(user, category_slug, administration_unit)
        except AssertionError as e:
            messages.error(request, str(e))

    def extend(self, request):
        self.extend_for(
            request, self.user, self.category.slug, self.administration_unit
        )

    @staticmethod
    def get_membership_actions(obj, can_change, separator=", "):
        inline_actions = []
        if obj.year < today().year:
            inline_actions.append(
                f'<input type="submit" name="_extend_membership_{obj.id}" value="Prodloužit">'
            )
        if can_change:
            inline_actions.append(
                f'<input type="submit" name="_change_membership_{obj.id}" value="Změnit">'
            )
        if can_change:
            inline_actions.append(
                f'<input type="submit" name="_cancel_membership_{obj.id}" value="Zrušit">'
            )

        return mark_safe(separator.join(inline_actions))

    @classmethod
    def process_action(cls, request):
        for key in request.POST:
            if key.startswith("_extend_membership_"):
                membership_id = int(key.split("_")[3])
                membership = cls.objects.get(id=membership_id)
                membership.extend(request)
                return HttpResponseRedirect(request.get_full_path())

            if key.startswith("_change_membership_"):
                membership_id = int(key.split("_")[3])
                return HttpResponseRedirect(
                    reverse(
                        "admin:bis_membership_change",
                        kwargs={"object_id": membership_id},
                    )
                )
            if key.startswith("_cancel_membership_"):
                membership_id = int(key.split("_")[3])
                membership = cls.objects.get(id=membership_id)
                membership.delete()
                return HttpResponseRedirect(request.get_full_path())

    @classmethod
    def filter_queryset(cls, queryset, perm):
        return queryset.filter(administration_unit__board_members=perm.user)

    @permission_cache
    def has_edit_permission(self, user):
        return self.year == today().year and self.user.has_edit_permission(user)

    def clean(self):
        if Membership.objects.filter(
            year=self.year,
            administration_unit=self.administration_unit_id,
            user=self.user_id,
        ).exclude(id=self.id):
            raise ValidationError(
                f"{self.user} již má pod {self.administration_unit} v roce {self.year} jiné členství."
            )

    def save(self, *args, **kwargs):
        if not is_validation_paused():
            self.clean()
        self._year = date(self.year, 1, 1)
        super().save(*args, **kwargs)


@translate_model
class Qualification(m.Model):
    user = m.ForeignKey(User, on_delete=CASCADE, related_name="qualifications")
    category = m.ForeignKey(
        QualificationCategory, on_delete=PROTECT, related_name="qualifications"
    )
    valid_since = m.DateField()
    valid_till = m.DateField()
    approved_by = m.ForeignKey(
        User, on_delete=PROTECT, related_name="approved_qualifications"
    )

    _import_id = m.CharField(max_length=15, default="")

    class Meta:
        ordering = ("id",)

    def __str__(self):
        return f"{self.category} (od {date_format(self.valid_since)} do {date_format(self.valid_till)})"

    def clean(self):
        approved_with = [
            category.slug for category in self.category.can_be_approved_with.all()
        ]
        if not (
            self.category.slug == "organizer_without_education"
            or self.approved_by.is_office_worker
            or self.approved_by.is_superuser
            or Qualification.user_has_required_qualification(
                self.approved_by, approved_with
            )
        ):
            approved_with = " nebo ".join(
                [str(c) for c in self.category.can_be_approved_with.all()]
            )
            raise ValidationError(
                f"Kvalifikace typu {self.category} musí být schválena člověkem s kvalifikací "
                f"{approved_with}, kvalifikací nadřazenou nebo ústředím."
            )

    def save(self, *args, **kwargs):
        if not is_validation_paused():
            self.clean()
        super().save(*args, **kwargs)

    @classmethod
    def user_has_required_qualification(cls, user, required_one_of, to_date=None):
        qualifications = user.get_qualifications(to_date)
        for qualification in qualifications:
            for slug in qualification.category.get_slugs():
                if slug in required_one_of:
                    return True

    @classmethod
    def get_expiring_qualifications(cls, to_date, queryset=None):
        if queryset is None:
            queryset = cls.objects.all()

        for qualification in queryset:
            if not cls.user_has_required_qualification(
                qualification.user,
                [qualification.category.slug],
                to_date + timedelta(days=1),
            ):
                yield qualification

    @classmethod
    def validate_main_organizer(cls, event, main_organizer: User):
        age = main_organizer.age
        intended_for = event.intended_for.slug
        group = event.group.slug
        category = event.category.slug

        if not main_organizer.email:
            raise ValidationError("Hlavní organizátor nemá uvedený email")

        qualification_required_for_categories = {
            # old slugs
            "internal__section_meeting",
            "public__volunteering",
            "public__only_experiential",
            "public__educational__course",
            "public__educational__ohb",
            "public__other__for_public",
            # new slugs
            "section_meeting",
            "section_event",
            "volunteering",
            "experiential",
            "public_educational",
            "internal_educational",
            "internal_educational_full",
        }

        section_meeting_categories = {
            "internal__section_meeting",
            "section_meeting",
            "section_event",
        }
        ohb_categories = {
            "public__educational__ohb",
            "internal_educational_full",
        }

        if category not in qualification_required_for_categories:
            return

        if not age:
            raise ValidationError("Není znám věk hlavního organizátora")

        if age < 18:
            raise ValidationError("Hlavní organizátor musí mít aspoň 18 let")

        required_one_of = set()

        if intended_for == "for_kids":
            if group == "camp" or category in section_meeting_categories:
                required_one_of = {"kids_leader"}
            else:
                required_one_of = {"kids_intern"}

        if intended_for == "for_parents_with_kids":
            if group == "camp":
                required_one_of = {"kids_leader", "organizer"}
            if group == "weekend_event":
                required_one_of = {"kids_intern", "weekend_organizer"}

        if intended_for in {
            "for_all",
            "for_young_and_adult",
            "for_first_time_participant",
        }:
            if group == "camp":
                required_one_of = {"organizer"}
            if group == "weekend_event":
                required_one_of = {"weekend_organizer"}

        if category in ohb_categories:
            required_one_of = {"instructor"}

        if required_one_of:
            if not cls.user_has_required_qualification(
                main_organizer, required_one_of, event.start
            ):
                categories = [
                    str(QualificationCategory.objects.get(slug=slug))
                    for slug in required_one_of
                ]
                raise ValidationError(
                    f"Hlavní organizátor {main_organizer} musí mít kvalifikaci "
                    f"{' nebo '.join(categories)} nebo kvalifikací nadřazenou."
                )


@translate_model
class QualificationNote(m.Model):
    user = m.ForeignKey(User, on_delete=CASCADE, related_name="qualification_notes")
    created_by = m.ForeignKey(User, on_delete=CASCADE, related_name="+")
    education_members_note = m.TextField()
    created_at = m.DateField(auto_now_add=True)

    class Meta:
        ordering = ("id",)

    def __str__(self):
        return f"Poznámka ze {self.created_at}"
