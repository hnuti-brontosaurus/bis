"""The nest_boxes part of the MCP GraphQL schema, merged by `bis.mcp_schema`.

Import it only through `bis.mcp_schema`, see the note there.

Box locations are not public, so the list roots show only the areas the
account manages (`nest_boxes.permissions`); a bot manages every area. The
statistics roots are the public figures of /budky/statistiky/, for everyone.

A box moved to another area keeps its past batches and their checks, so the
relations that can cross areas (a batch's boxes and checks, a box's batches, a
check's batch) are resolvers over a filtered prefetch: they show only managed
rows, and filters and aggregates cannot walk through them. Batch tokens grant
access to the boxes and are left out.
"""

from typing import Annotated

import strawberry
import strawberry_django
from api.nest_boxes.views.public import _regions as public_regions
from api.nest_boxes.views.public import _serialize_areas
from bis.mcp_schema import (
    AdministrationUnitType,
    RegionType,
    UserType,
    _category_type,
    _media_url,
    list_rows,
    personal,
)
from categories.models import (
    NestBoxEndReason,
    NestBoxNotCleanedReason,
    NestBoxOccupant,
)
from categories.models import NestBoxType as NestBoxKind
from django.db.models import Prefetch
from nest_boxes.models import Area, Batch, Check, CheckPhoto, NestBox, NestBoxHistory
from nest_boxes.permissions import manageable_areas
from nest_boxes.statistics import (
    default_season,
    season_statistics,
    statistics_by_season,
)
from strawberry import auto
from strawberry.scalars import JSON
from strawberry_django.optimizer import optimize


def _areas(request, queryset):
    return queryset.filter(pk__in=manageable_areas(request.user))


def _boxes(request, queryset):
    return queryset.with_season_state().filter(area__in=manageable_areas(request.user))


def _checks(request, queryset):
    return queryset.filter(box__area__in=manageable_areas(request.user))


def _batches(request, queryset):
    return queryset.filter(area__in=manageable_areas(request.user))


TypeIds = Annotated[
    list[int] | None,
    strawberry.argument(
        description="Only boxes of these types (nestBoxes { type { id } })."
    ),
]

DATASETS = {
    "nest_box_areas": Area,
    "nest_boxes": NestBox,
    "nest_box_checks": Check,
    "nest_box_batches": Batch,
}
VISIBILITY = {Area: _areas, NestBox: _boxes, Check: _checks, Batch: _batches}


def _visible(name, model):
    """Prefetches the visible rows of a relation to `visible_<name>`."""

    def prefetch(info):
        queryset = VISIBILITY[model](info.context["request"], model.objects.all())
        return Prefetch(
            name, queryset=optimize(queryset, info), to_attr=f"visible_{name}"
        )

    return prefetch


NestBoxKindType = _category_type(NestBoxKind)
NestBoxOccupantType = _category_type(NestBoxOccupant)
NestBoxEndReasonType = _category_type(NestBoxEndReason)


@strawberry_django.type(NestBoxNotCleanedReason, fields="__all__")
class NestBoxNotCleanedReasonType:
    occupant: NestBoxOccupantType | None


@strawberry_django.type(Area, name="NestBoxAreaType", fields=["id", "name", "note"])
class AreaType:
    administration_unit: AdministrationUnitType
    boxes: list["BoxType"]
    batches: list["BatchType"]


@strawberry_django.type(
    NestBox,
    name="NestBoxType",
    fields=[
        "id",
        "name",
        "previous_names",
        "status",
        "planned_radius",
        "elevation",
        "hole_shape",
        "hole_size",
        "opening",
        "material",
        "note",
        "installed_on",
        "ended_on",
        "closest_distance",
        "closest_same_type_distance",
        "old_id",
        "created_at",
    ],
)
class BoxType:
    area: AreaType
    region: RegionType | None
    type: NestBoxKindType | None
    end_reason: NestBoxEndReasonType | None
    created_by: UserType | None
    checks: list["CheckType"]
    history: list["HistoryType"]

    @classmethod
    def get_queryset(cls, queryset, info, **kwargs):
        # A nested list starts from the base manager, which lacks the
        # season state annotations
        return _boxes(info.context["request"], NestBox.objects.all())

    @strawberry_django.field(only=["location"])
    def latitude(self) -> float:
        return self.location.y

    @strawberry_django.field(only=["location"])
    def longitude(self) -> float:
        return self.location.x

    @strawberry_django.field(
        description="Has a confirmed check since the import of the old database."
    )
    def is_verified(self) -> bool:
        return self.is_verified

    @strawberry_django.field(
        description="Verified, hanging and closer to another box than allowed."
    )
    def should_be_moved(self) -> bool | None:
        return self.should_be_moved

    @strawberry_django.field(
        description="This season: planned, to_check, attention or done; null once ended."
    )
    def season_state(self) -> str | None:
        return self.season_state

    @strawberry_django.field(prefetch_related=_visible("batches", Batch))
    def batches(self) -> list["BatchType"]:
        return self.visible_batches


@strawberry_django.type(
    CheckPhoto, name="NestBoxCheckPhotoType", fields=["id", "order"]
)
class CheckPhotoType:
    @strawberry_django.field(only=["photo"])
    def url(self) -> str | None:
        return _media_url(self.photo)


@strawberry_django.type(
    Check,
    name="NestBoxCheckType",
    fields=[
        "id",
        "date",
        "season",
        "made_at",
        "is_confirmed",
        "confirmed_at",
        "found",
        "cleaning",
        "contents",
        "eggs_left",
        "dead_birds",
        "breeding_note",
        "box_left",
        "box_changes",
        "note",
        "is_historical",
    ],
)
class CheckType:
    volunteer_nickname: auto = personal()
    volunteer_email: auto = personal()
    box: BoxType
    entered_by: UserType | None
    confirmed_by: UserType | None
    cleaned_by: AdministrationUnitType
    not_cleaned_reason: NestBoxNotCleanedReasonType | None
    occupants: list[NestBoxOccupantType]
    photos: list[CheckPhotoType]

    @strawberry_django.field(prefetch_related=_visible("batch", Batch))
    def batch(self) -> "BatchType | None":
        return self.visible_batch


@strawberry_django.type(
    NestBoxHistory, name="NestBoxHistoryType", fields=["id", "date", "changes"]
)
class HistoryType:
    user: UserType | None
    box_check: CheckType | None


@strawberry_django.type(
    Batch,
    name="NestBoxBatchType",
    fields=["id", "name", "created_at", "closed_at", "confirmed_at"],
)
class BatchType:
    area: AreaType
    cleaned_by: AdministrationUnitType
    created_by: UserType | None
    confirmed_by: UserType | None

    @strawberry_django.field(prefetch_related=_visible("boxes", NestBox))
    def boxes(self) -> list[BoxType]:
        return self.visible_boxes

    @strawberry_django.field(prefetch_related=_visible("checks", Check))
    def checks(self) -> list[CheckType]:
        return self.visible_checks


@strawberry.type
class Query:
    @strawberry.field(
        description="Public nest box figures of one season (July–June, named by its first year), per area and in total: boxes, cleaned, inspected, occupied, the previous season's figures and this season's states."
    )
    def nest_box_statistics(
        self,
        season: Annotated[
            int | None,
            strawberry.argument(
                description="Defaults to the current season once anything is checked in it, else the one before."
            ),
        ] = None,
        type_ids: TypeIds = None,
    ) -> JSON:
        season = default_season() if season is None else season
        return _serialize_areas(season_statistics(season, type_ids or ()))

    @strawberry.field(
        description="Public nest box figures of every season, per area: boxes, cleaned, inspected, occupied and bird_occupied, aligned with `seasons`, newest first."
    )
    def nest_box_statistics_by_season(self, type_ids: TypeIds = None) -> JSON:
        return _serialize_areas(statistics_by_season(type_ids or ()))

    @strawberry.field(
        description="Public count of nest boxes in use per region (kraj)."
    )
    def nest_box_regions(self) -> JSON:
        return public_regions()

    @strawberry.field(
        description="Nest box areas (budky) the account manages, with their unit, boxes and batches."
    )
    def nest_box_areas(
        self,
        info: strawberry.types.Info,
        filters: JSON | None = None,
        ordering: list[str] | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AreaType]:
        return list_rows(info, "nest_box_areas", filters, ordering, limit, offset)

    @strawberry.field(
        description="Nest boxes in the managed areas: status, type, location, this season's state, checks and history."
    )
    def nest_boxes(
        self,
        info: strawberry.types.Info,
        filters: JSON | None = None,
        ordering: list[str] | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[BoxType]:
        return list_rows(info, "nest_boxes", filters, ordering, limit, offset)

    @strawberry.field(
        description="Checks of nest boxes (kontroly), one per box and season: found, cleaning, contents, occupants, the state the box was left in."
    )
    def nest_box_checks(
        self,
        info: strawberry.types.Info,
        filters: JSON | None = None,
        ordering: list[str] | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[CheckType]:
        return list_rows(info, "nest_box_checks", filters, ordering, limit, offset)

    @strawberry.field(
        description="Batches of nest boxes (obchůzky) handed to volunteers, with their boxes and checks."
    )
    def nest_box_batches(
        self,
        info: strawberry.types.Info,
        filters: JSON | None = None,
        ordering: list[str] | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[BatchType]:
        return list_rows(info, "nest_box_batches", filters, ordering, limit, offset)
