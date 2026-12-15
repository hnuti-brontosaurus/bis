"""Who may see and change what, model by model.

Every app's `policies.py` registers a `Policy` for each of its models, and
`policy(user, model, source)` finds it; a model without one raises `KeyError`
rather than allowing anything. `source` is "frontend" for the REST APIs and
the pages built on them, "backend" for the admin, "mcp" for the MCP: its
queries and the REST calls its tools make (`source_of`). BIS models show the
MCP the admin's rows, the apps' models (`AppPolicy`) their REST API's. What an
LLM may be shown of those rows is narrowed further by `common.access`.

A bot (`User.is_bot`) acts only through the MCP, where its roles decide what it
may, as anyone's do; anywhere else it sees only its own user, which
signing in needs, and may do nothing.

A policy declares, and the names say which kind a name is:

- `can_view`, `can_add`, `can_change`, `can_delete`: per action a tuple of
  grants, any of which allows it. A grant is a role (`IS_BOARD_MEMBER`,
  `CAN_SEE_ALL`, …), or a role `.if_editable`, which allows only without an
  object or when the user may edit (for `can_delete`: delete) the object, or
  `.if_object`, which needs one. `can_view` is the admin's; the frontend and
  the MCP may view every model, and their rows are what `filter_visible`
  leaves.
  `can_view_all_rows` are the grants that see every row.
- `visible_rows`, `editable_rows`, `deletable_rows` (editable by default): the
  row rules, each narrowing a given queryset, for whoever is not in
  `can_view_all_rows`.
- `may_*()`: any other question of who may do what, by name.

Each row rule and `may_*` carries a `@label`, the Czech line /docs/access/
shows for it, and `reach(action)` tells that page how far an action goes.

Callers use `filter_visible(queryset)`, `can_edit_row(obj)` and
`can_delete_row(obj)`, which ask the row rules about one row, so a check and a
list cannot disagree, and the `has_*_permission` methods the admin and DRF
call.

An admin inline asks about the object of the page it sits on, not about one of
its own rows, so `.if_editable` asks the object's own policy whether it may be
edited.
"""

from functools import wraps

from django.core.exceptions import EmptyResultSet
from django.utils.module_loading import autodiscover_modules

ALL, SOME, NONE = "all", "some", "none"

_policies = {}


def register(*models):
    def decorator(policy_class):
        for model in models:
            if model in _policies:
                raise ValueError(f"{model.__name__} already has a policy")
            _policies[model] = policy_class
        return policy_class

    return decorator


def autodiscover():
    autodiscover_modules("policies")


def label(text, rule=None):
    """The Czech line /docs/access/ shows for a row rule or a `may_*`. A
    `may_*` that asks about a row or a request also spells out its `rule`,
    which the page cannot evaluate."""

    def decorator(method):
        method.label = text
        method.rule = rule
        return method

    return decorator


def policy(user, model, source):
    return _policies[model](user, model, source)


def registered_models():
    return set(_policies)


def admin_app_labels(user):
    """The apps the admin shows: those with a model the user may view there."""
    if not IS_ADMIN_USER.test(user):
        return set()
    return {
        model._meta.app_label
        for model in _policies
        if policy(user, model, "backend").has_view_permission()
    }


def source_of(request):
    """The REST APIs also serve the MCP's tools, which mark their requests."""
    return "mcp" if getattr(request, "via_mcp", False) else "frontend"


def policy_of(request, model):
    return policy(request.user, model, source_of(request))


class Grant:
    def __init__(self, test, editable=False, needs_object=False):
        self.test = test
        self.editable = editable
        self.needs_object = needs_object

    def allows(self, policy, obj, deleting=False):
        if not self.test(policy.user):
            return False
        if obj is None:
            return not self.needs_object
        if not self.editable:
            return True
        # An inline asks about the object of its page, which it may change
        # while editing that page, so only an own row asks `can_delete`.
        if deleting and isinstance(obj, policy.model):
            return policy.can_delete_row(obj)
        return policy.of(type(obj)).can_edit_row(obj)

    @property
    def if_editable(self):
        return Grant(self.test, True, self.needs_object)

    @property
    def if_object(self):
        return Grant(self.test, self.editable, True)

    def __or__(self, other):
        return Grant(lambda user: self.test(user) or other.test(user))


def role(name):
    """A grant to whoever has the `User` role property `name`."""
    return Grant(lambda user: user.is_authenticated and getattr(user, name))


EVERYONE = Grant(lambda user: True)
NOBODY = Grant(lambda user: False)
IS_SIGNED_IN = Grant(lambda user: user.is_authenticated)
IS_SUPERUSER = role("is_superuser")
IS_OFFICE_WORKER = role("is_office_worker")
IS_EDUCATION_MEMBER = role("is_education_member")
IS_FUNDRAISER = role("is_fundraiser")
IS_BOARD_MEMBER = role("is_board_member")
IS_CHAIRMAN = role("is_chairman")
IS_ORGANIZER = role("is_organizer")
CAN_SEE_ALL = (
    IS_SUPERUSER
    | IS_OFFICE_WORKER
    | role("is_auditor")
    | role("is_executive")
    | IS_FUNDRAISER
)
IS_BOT = role("is_bot")
HAS_ROLE = Grant(lambda user: user.is_authenticated and not user.is_member_only)
# Who signs in to the admin; what it shows them is the backend policies'.
IS_ADMIN_USER = Grant(
    lambda user: (
        (CAN_SEE_ALL | IS_EDUCATION_MEMBER | IS_BOARD_MEMBER).test(user)
        and not user.is_bot
    )
)
# The office's own decisions, which nobody else in BIS makes.
OFFICE_AND_SUPERUSERS = (IS_SUPERUSER, IS_OFFICE_WORKER)


def cached_per_user(method):
    """An admin page asks about one object many times, and its inlines ask
    about it again."""

    @wraps(method)
    def wrapper(self, obj, *args):
        cache = obj.__dict__.setdefault("_policy_cache", {})
        key = (method.__qualname__, self.user.pk, args)
        if key not in cache:
            cache[key] = method(self, obj, *args)
        return cache[key]

    return wrapper


class Policy:
    can_view = can_add = can_change = can_delete = ()
    can_view_all_rows = (CAN_SEE_ALL,)

    def __init__(self, user, model, source):
        self.user = user
        self.model = model
        self.source = source

    def of(self, model):
        return policy(self.user, model, self.source)

    @property
    def is_bot(self):
        return IS_BOT.test(self.user)

    def _bot_outside_mcp(self):
        return self.is_bot and self.source != "mcp"

    def _granted(self, grants, obj=None, deleting=False):
        if self._bot_outside_mcp():
            return False
        return any(grant.allows(self, obj, deleting) for grant in grants)

    def has_view_permission(self, obj=None):
        return self.source != "backend" or self._granted(self.can_view, obj)

    @label("Hledat dotazy DjangoQL")
    def may_query_freely(self):
        """DjangoQL search: its suggestions and lookups reach past the rows a
        user may see."""
        return self._granted((CAN_SEE_ALL,), None)

    @label("Uložit záznam bez kontroly")
    def may_save_without_validation(self):
        return self._granted((IS_SUPERUSER,), None)

    def reach(self, action):
        """How far an action ("view", "add", "change", "delete") goes for the
        user: over all rows, some or none. An `.if_editable` grant reaches the
        editable rows, so a rule that depends on the row or on the request
        has to be such a grant to show here as some."""
        if action == "view":
            if not self.has_view_permission():
                return NONE
            return self._rows_reach(self.filter_visible)
        if self._bot_outside_mcp():
            return NONE
        grants = [
            grant for grant in getattr(self, f"can_{action}") if grant.test(self.user)
        ]
        if any(not grant.editable and not grant.needs_object for grant in grants):
            return ALL
        if not grants:
            return NONE
        return self._rows_reach(
            self.deletable_rows if action == "delete" else self.editable_rows
        )

    def _rows_reach(self, rule):
        """A rule without a definition is an inline's, decided by the row it
        belongs to."""
        rows = self.model._default_manager.all()
        try:
            kept = rule(rows)
            if kept.query.is_empty():
                return NONE
            return ALL if str(kept.query) == str(rows.query) else SOME
        except (NotImplementedError, EmptyResultSet):
            return SOME

    # `data` is what a REST request sends, for the apps' rules that depend on
    # it: whose recipe a create makes, which gallery a photo goes to.
    def has_add_permission(self, obj=None, data=None):
        return self._granted(self.can_add, obj)

    def has_change_permission(self, obj=None, data=None):
        return self._granted(self.can_change, obj)

    def has_delete_permission(self, obj=None):
        return self._granted(self.can_delete, obj, deleting=True)

    def sees_all_rows(self):
        return not self._bot_outside_mcp() and self._granted_all_rows()

    def _granted_all_rows(self):
        return any(grant.test(self.user) for grant in self.can_view_all_rows)

    def filter_visible(self, queryset=None):
        """The rows of `queryset`, all of the model's by default, the user may
        see: what callers use."""
        if queryset is None:
            queryset = self.model._default_manager.all()
        if self.sees_all_rows():
            return queryset
        if self._bot_outside_mcp():
            return queryset.none()
        return self.visible_rows(queryset)

    def visible_rows(self, queryset):
        """The rule for whoever is not in `can_view_all_rows`."""
        raise NotImplementedError(f"{self.model.__name__} has no row rule")

    def editable_rows(self, queryset):
        raise NotImplementedError(f"{self.model.__name__} has no edit rule")

    def deletable_rows(self, queryset):
        return self.editable_rows(queryset)

    @cached_per_user
    def can_edit_row(self, obj, *args):
        rows = self.model._default_manager.filter(pk=obj.pk)
        return self.editable_rows(rows, *args).exists()

    @cached_per_user
    def can_delete_row(self, obj):
        rows = self.model._default_manager.filter(pk=obj.pk)
        return self.deletable_rows(rows).exists()


class StaffPolicy(Policy):
    """Models only the office and the superusers manage."""

    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER)
    can_add = can_change = can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)


class CategoryPolicy(Policy):
    """Fixed lists everyone may read and nobody edits in BIS."""

    can_view = (CAN_SEE_ALL,)
    can_view_all_rows = (EVERYONE,)


class AppPolicy(Policy):
    """A model of the cookbook, the game book or the nest boxes, apps with
    readers of their own, anonymous ones included. Their REST API and the MCP
    follow the app's rules: the grants, or `may_add` / `may_change` /
    `may_delete` where a rule depends on what the request sends. The admin is
    the superusers' tool for fixing data, outside those rules."""

    can_view_all_rows = ()
    can_admin_edit = True

    def has_view_permission(self, obj=None):
        return self.source != "backend" or IS_SUPERUSER.test(self.user)

    def has_add_permission(self, obj=None, data=None):
        return self._decide(lambda: self.may_add(obj, data or {}))

    def has_change_permission(self, obj=None, data=None):
        return self._decide(lambda: self.may_change(obj, data or {}))

    def has_delete_permission(self, obj=None):
        return self._decide(lambda: self.may_delete(obj))

    def reach(self, action):
        if self.source == "backend" and action != "view":
            return ALL if self._decide(lambda: True) else NONE
        return super().reach(action)

    def _decide(self, rule):
        if self.source == "backend":
            return self.can_admin_edit and IS_SUPERUSER.test(self.user)
        return not self._bot_outside_mcp() and rule()

    def _granted(self, grants, obj=None, deleting=False):
        if self.source == "backend":
            return IS_SUPERUSER.test(self.user)
        return super()._granted(grants, obj, deleting)

    def sees_all_rows(self):
        if self.source == "backend":
            return IS_SUPERUSER.test(self.user)
        return super().sees_all_rows()

    def filter_visible(self, queryset=None):
        rows = super().filter_visible(queryset)
        if self.source == "backend" and not self.sees_all_rows():
            return rows.none()
        return rows

    def may_add(self, obj, data):
        return self._granted(self.can_add, obj)

    def may_change(self, obj, data):
        return self._granted(self.can_change, obj)

    def may_delete(self, obj):
        return self._granted(self.can_delete, obj, deleting=True)

    def visible_rows(self, queryset):
        return queryset.none()
