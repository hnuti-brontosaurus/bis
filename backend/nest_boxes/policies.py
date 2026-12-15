"""The nest boxes' rules, one `AppPolicy` per model.

A budkař, superuser or bot (`manages_all`) manages every area and edits the
help; a unit's board and the unit's own budkaři (`AdministrationUnit.
nest_box_managers`) manage that unit's areas, like a "lokalita" of the old
app. Each of them is a manager before the unit has any area, so that they can
create the first. A manager sees and changes the rows of the areas they
manage; the help is public. Batch links grant their volunteers what
`api/nest_boxes/views/links.py` allows, outside these rules.
"""

from administration_units.models import AdministrationUnit
from common.policies import (
    EVERYONE,
    IS_BOT,
    IS_SUPERUSER,
    AppPolicy,
    Grant,
    label,
    register,
    role,
)
from django.apps import apps
from django.db.models import Q
from nest_boxes.models import (
    Area,
    Batch,
    Check,
    CheckPhoto,
    HelpArticle,
    HelpImage,
    NestBox,
    NestBoxHistory,
)

IS_NEST_BOX_CLEANER = IS_SUPERUSER | role("is_nest_box_manager") | IS_BOT


def _managed_units(user):
    if not user.is_authenticated:
        return AdministrationUnit.objects.none()
    if IS_NEST_BOX_CLEANER.test(user):
        return AdministrationUnit.objects.all()
    return AdministrationUnit.objects.filter(
        Q(pk__in=user.administration_units.values("pk"))
        | Q(pk__in=user.nest_box_units.values("pk"))
    )


IS_NEST_BOX_MANAGER = Grant(lambda user: _managed_units(user).exists())


class NestBoxPolicy(AppPolicy):
    can_view_all_rows = (IS_NEST_BOX_CLEANER,)

    def managed_units(self):
        """The units whose areas the user manages: through their board, or as
        one of the unit's own budkaři."""
        if self._bot_outside_mcp():
            return AdministrationUnit.objects.none()
        return _managed_units(self.user)

    @label("Nahrát databázi staré aplikace")
    def may_import_old_nest_boxes(self):
        """The import of the old app's database, which replaces everything."""
        return self._granted((IS_SUPERUSER,), None)


# The path from each model to its area.
AREA_PATHS = {
    Area: "pk",
    NestBox: "area",
    Check: "box__area",
    Batch: "area",
    CheckPhoto: "box_check__box__area",
    NestBoxHistory: "box__area",
}


@register(*AREA_PATHS)
class AreaRowPolicy(NestBoxPolicy):
    """`add` with no object is being a manager at all: the views check the
    area a new row names with `has_change_permission(area)`."""

    can_add = can_change = can_delete = (IS_NEST_BOX_MANAGER.if_editable,)

    @label("V lokalitách, které spravuje")
    def visible_rows(self, queryset):
        if not IS_NEST_BOX_MANAGER.test(self.user):
            return queryset.none()
        areas = Area.objects.filter(administration_unit__in=_managed_units(self.user))
        return queryset.filter(**{f"{AREA_PATHS[self.model]}__in": areas})

    @label("V lokalitách, které spravuje")
    def editable_rows(self, queryset):
        return (
            queryset
            if IS_NEST_BOX_CLEANER.test(self.user)
            else self.visible_rows(queryset)
        )


@register(HelpArticle, HelpImage)
class HelpPolicy(NestBoxPolicy):
    can_view_all_rows = (EVERYONE,)
    can_add = can_change = can_delete = (IS_NEST_BOX_CLEANER,)


register(
    *(
        model
        for model in apps.get_app_config("nest_boxes").get_models()
        if model not in (*AREA_PATHS, HelpArticle, HelpImage)
    )
)(NestBoxPolicy)
