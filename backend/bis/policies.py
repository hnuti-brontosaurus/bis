from bis.helpers import filter_queryset_with_multiple_or_queries
from bis.models import (
    EYCACard,
    Location,
    LocationContactPerson,
    LocationPatron,
    LocationPhoto,
    Membership,
    Qualification,
    QualificationNote,
    User,
    UserAddress,
    UserClosePerson,
    UserContactAddress,
    UserEmail,
)
from common.policies import (
    CAN_SEE_ALL,
    EVERYONE,
    HAS_ROLE,
    IS_BOARD_MEMBER,
    IS_CHAIRMAN,
    IS_EDUCATION_MEMBER,
    IS_FUNDRAISER,
    IS_OFFICE_WORKER,
    IS_ORGANIZER,
    IS_SIGNED_IN,
    IS_SUPERUSER,
    OFFICE_AND_SUPERUSERS,
    Policy,
    label,
    register,
)
from dateutil.utils import today
from django.db.models import Exists, OuterRef, Q
from event.models import Event, EventRecord
from questionnaire.models import EventApplication


@register(Location)
class LocationPolicy(Policy):
    can_view = (EVERYONE,)
    can_add = can_change = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        (IS_ORGANIZER | IS_BOARD_MEMBER).if_editable,
    )
    can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)
    can_view_all_rows = (EVERYONE,)

    @label("Všechny, kdo mají v BISu nějakou roli")
    def editable_rows(self, queryset):
        return queryset if HAS_ROLE.test(self.user) else queryset.none()

    @label("Sloučit lokality")
    def may_merge(self):
        if self.source == "mcp":
            return self._granted((IS_SUPERUSER,), None)
        return self._granted((IS_SUPERUSER, IS_OFFICE_WORKER, IS_CHAIRMAN), None)


@register(LocationPhoto)
class LocationPhotoPolicy(Policy):
    can_view = (EVERYONE,)
    can_add = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        (IS_ORGANIZER | IS_BOARD_MEMBER).if_editable,
    )
    can_change = can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)
    can_view_all_rows = (EVERYONE,)

    @label("Fotky lokalit, které smí upravit")
    def editable_rows(self, queryset):
        return queryset.filter(
            location__in=self.of(Location).editable_rows(Location.objects.all())
        )


@register(LocationContactPerson, LocationPatron)
class LocationContactPolicy(Policy):
    can_view = (EVERYONE,)
    can_add = can_change = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        (IS_ORGANIZER | IS_BOARD_MEMBER).if_editable,
    )
    can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)
    can_view_all_rows = (EVERYONE,)

    @label("U lokalit, které smí upravit")
    def editable_rows(self, queryset):
        return queryset.filter(
            location__in=self.of(Location).editable_rows(Location.objects.all())
        )


@register(User)
class UserPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER, IS_EDUCATION_MEMBER)
    can_add = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        IS_EDUCATION_MEMBER,
        IS_FUNDRAISER,
        (IS_ORGANIZER | IS_BOARD_MEMBER).if_editable,
    )
    can_change = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        IS_EDUCATION_MEMBER,
        IS_FUNDRAISER,
        EVERYONE.if_editable,
    )
    can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)

    @label("Hledat lidi podle jména nebo e-mailu")
    def may_search(self):
        """Organizers add people to their events by name or email."""
        return self._granted((IS_SIGNED_IN,), None)

    @label("Spravovat interní záznam člověka: poznámky, štítky, chování")
    def may_manage_records(self):
        """The office's part of a person's record: notes, behaviour issues,
        tags, a record without a birthday."""
        return self._granted(OFFICE_AND_SUPERUSERS, None)

    @label("Spravovat tokeny, boty a co smí vidět AI")
    def may_manage_access(self):
        """Tokens, bot accounts and what an account's LLM may see."""
        return self._granted((IS_SUPERUSER,), None)

    @label(
        "Změnit e-mail (a tím přihlášení) člověka",
        "Svůj vždy, superuser komukoli. Kancelář ne superuserům; rada ne "
        "kanceláři, superuserům ani členům rady jiného článku; organizátor nikomu "
        "z nich.",
    )
    def may_change_email(self, person):
        """Nobody changes the email, and so the login, of someone above them:
        the office of a superuser, a board of the office or of a board member
        of another unit, an organizer of any of those."""
        if self._bot_outside_mcp():
            return False
        if person == self.user or IS_SUPERUSER.test(self.user):
            return True
        if IS_OFFICE_WORKER.test(self.user):
            return not IS_SUPERUSER.test(person)
        if IS_BOARD_MEMBER.test(self.user):
            if (IS_SUPERUSER | IS_OFFICE_WORKER).test(person):
                return False
            return not IS_BOARD_MEMBER.test(person) or set(
                self.user.administration_units.all()
            ) <= set(person.administration_units.all())
        if IS_ORGANIZER.test(self.user):
            return not (IS_SUPERUSER | IS_OFFICE_WORKER | IS_BOARD_MEMBER).test(person)
        return True

    def filter_visible(self, queryset=None):
        if self._bot_outside_mcp():
            return queryset.filter(pk=self.user.pk)
        return super().filter_visible(queryset)

    @label(
        "Sebe, účastníky a organizátory svých akcí, přihlášené na ně a členy a dárce svých článků"
    )
    def visible_rows(self, queryset):
        if IS_EDUCATION_MEMBER.test(self.user):
            return queryset

        queries = [Q(id=self.user.id)]

        # Simple-list participations don't count toward "I see this user
        # because they participated in an event of mine" — the minimal
        # users created by the simple-list flow stay scoped to that
        # event's participants endpoint, not the global User list.
        full_list = "full-list"

        if self.source == "frontend":
            if IS_ORGANIZER.test(self.user):
                queries += [
                    Q(
                        participated_in_events__event__other_organizers=self.user,
                        participated_in_events__attendance_list_type=full_list,
                    ),
                    Q(events_where_was_organizer__other_organizers=self.user),
                    Q(
                        applications__event_registration__event__other_organizers=self.user
                    ),
                ]

        if IS_BOARD_MEMBER.test(self.user):
            queries += [
                Q(
                    participated_in_events__event__administration_units__board_members=self.user,
                    participated_in_events__attendance_list_type=full_list,
                ),
                Q(
                    events_where_was_organizer__administration_units__board_members=self.user
                ),
                Q(
                    applications__event_registration__event__administration_units__board_members=self.user
                ),
                Q(memberships__administration_unit__board_members=self.user),
            ]
            if self.source != "frontend":
                # The donor list was folded into the user list, so the donors
                # the viewer sees bring their users along.
                queries += [
                    Q(donor__regional_center_support__board_members=self.user),
                    Q(donor__basic_section_support__board_members=self.user),
                ]
        return filter_queryset_with_multiple_or_queries(queryset, queries)

    @label("Sebe, členy svých článků a lidi kolem akcí, které smí upravit")
    def editable_rows(self, queryset):
        """Oneself, the members of one's units and everyone around an event
        one may edit, archived ones included. Correlated `EXISTS` inside an
        OR stays a per-row index lookup; `pk__in` would make Postgres build
        each whole set even to check one user."""
        events = self.of(Event).editable_rows(Event.objects.all(), ignore_archived=True)
        user = OuterRef("pk")
        return queryset.filter(
            Q(pk=self.user.pk)
            | Exists(
                Membership.objects.filter(
                    user=user, administration_unit__board_members=self.user
                )
            )
            | Exists(
                EventApplication.objects.filter(
                    user=user, event_registration__event__in=events
                )
            )
            | Exists(
                EventRecord.participants.through.objects.filter(
                    user=user, eventrecord__event__in=events
                )
            )
            | Exists(
                Event.other_organizers.through.objects.filter(
                    user=user, event__in=events
                )
            )
        )


@register(UserEmail)
class UserEmailPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER)
    can_add = can_change = can_delete = (IS_SUPERUSER,)


@register(UserAddress)
class UserAddressPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER, IS_EDUCATION_MEMBER)
    can_add = can_change = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        IS_FUNDRAISER,
        EVERYONE.if_editable,
    )
    can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)


@register(EYCACard)
class EYCACardPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER)
    can_add = can_change = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        IS_FUNDRAISER,
        EVERYONE.if_editable,
    )
    can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)


@register(UserContactAddress, UserClosePerson)
class UserContactPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER, IS_EDUCATION_MEMBER)
    can_add = can_change = can_delete = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        IS_FUNDRAISER,
        EVERYONE.if_editable,
    )


@register(Membership)
class MembershipPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER)
    can_add = can_change = can_delete = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        IS_BOARD_MEMBER.if_editable,
    )

    @label("Členství ve svých článcích")
    def visible_rows(self, queryset):
        return queryset.filter(administration_unit__board_members=self.user)

    @label("Letošní členství lidí, které smí upravit")
    def editable_rows(self, queryset):
        return queryset.filter(
            year=today().year, user__in=self.of(User).editable_rows(User.objects.all())
        )

    @label(
        "Přidat členství do daného roku",
        "Do letoška, v lednu i do loňska; kancelář a superuser do kteréhokoli roku.",
    )
    def may_add_in_year(self, year):
        """January still belongs to the last year's membership drive."""
        current = today()
        allowed = {current.year, current.year - 1 if current.month == 1 else None}
        return year in allowed or self._granted(OFFICE_AND_SUPERUSERS, None)

    @label(
        "Přidat členství do daného článku",
        "Do článků, v jejichž radě je; kancelář a superuser do kteréhokoli.",
    )
    def may_add_to_unit(self, unit):
        return (
            self._granted(OFFICE_AND_SUPERUSERS, None)
            or self.user.administration_units.filter(pk=unit.pk).exists()
        )

    @label("Přesunout členství jinému člověku, článku nebo do jiného roku")
    def may_rewrite_memberships(self):
        """Move a membership to another person, unit or year."""
        return self._granted((IS_SUPERUSER,), None)


@register(Qualification)
class QualificationPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER, IS_EDUCATION_MEMBER)
    can_add = (IS_SUPERUSER, IS_OFFICE_WORKER, IS_EDUCATION_MEMBER)
    can_change = ()
    can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)

    @label(
        "Schválit kvalifikaci dané kategorie",
        "Kategorii, kterou smí schvalovat některá z jeho kvalifikací; "
        "organizátora bez vzdělání kdokoli; kancelář a superuser každou.",
    )
    def may_approve(self, category):
        """Whether the user, as the approver, may approve a qualification of
        the category: with one of its approving qualifications themselves."""
        approved_with = [c.slug for c in category.can_be_approved_with.all()]
        return (
            category.slug == "organizer_without_education"
            or self._granted(OFFICE_AND_SUPERUSERS, None)
            or Qualification.user_has_required_qualification(self.user, approved_with)
        )


@register(QualificationNote)
class QualificationNotePolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER)
    can_add = (IS_SUPERUSER, IS_OFFICE_WORKER, IS_EDUCATION_MEMBER)
    can_change = ()
    can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)
