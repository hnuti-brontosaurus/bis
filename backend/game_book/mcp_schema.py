"""The game_book part of the MCP GraphQL schema, merged by `bis.mcp_schema`.

Import it only through `bis.mcp_schema`, see the note there.

Games are reached only from the `games` and `game` roots, so the game book's
visibility rules apply to every game shown. Comments are a resolver rather
than a relation, so filters and aggregates cannot walk into private ones.
"""

from typing import Annotated

import strawberry
import strawberry_django
from bis.mcp_schema import (
    AdministrationUnitType,
    EventType,
    UserType,
    _media_url,
    _permitted,
    list_rows,
)
from django.conf import settings
from django.db.models import Count, Prefetch
from game_book.models import (
    Comment,
    CommentFile,
    Game,
    GameFile,
    PlayedAt,
    PlayedAtFile,
)
from game_book.permissions import filter_visible_comments, filter_visible_games
from game_book_categories.models import (
    BaseCategory,
    GameLengthCategory,
    LocationCategory,
    MaterialRequirementCategory,
    MentalCategory,
    OrganizersNumberCategory,
    ParticipantAgeCategory,
    ParticipantNumberCategory,
    PhysicalCategory,
    PreparationLengthCategory,
    Tag,
)
from strawberry.scalars import JSON

DATASETS = {"games": Game}
VISIBILITY = {
    Game: lambda request, queryset: filter_visible_games(request.user, queryset)
}

CATEGORY_FIELDS = [
    field
    for field in Game._meta.get_fields()
    if field.is_relation
    and not field.auto_created
    and issubclass(field.related_model, BaseCategory)
]


def _category_type(model, name):
    return strawberry_django.type(model, name=name, fields="__all__")(
        type(name, (), {})
    )


GameTagType = _category_type(Tag, "GameTagType")
PhysicalCategoryType = _category_type(PhysicalCategory, "PhysicalCategoryType")
MentalCategoryType = _category_type(MentalCategory, "MentalCategoryType")
LocationCategoryType = _category_type(LocationCategory, "LocationCategoryType")
ParticipantNumberCategoryType = _category_type(
    ParticipantNumberCategory, "ParticipantNumberCategoryType"
)
ParticipantAgeCategoryType = _category_type(
    ParticipantAgeCategory, "ParticipantAgeCategoryType"
)
GameLengthCategoryType = _category_type(GameLengthCategory, "GameLengthCategoryType")
PreparationLengthCategoryType = _category_type(
    PreparationLengthCategory, "PreparationLengthCategoryType"
)
MaterialRequirementCategoryType = _category_type(
    MaterialRequirementCategory, "MaterialRequirementCategoryType"
)
OrganizersNumberCategoryType = _category_type(
    OrganizersNumberCategory, "OrganizersNumberCategoryType"
)


def _file_type(model, name):
    @strawberry_django.type(model, name=name, fields=["id"])
    class FileType:
        @strawberry_django.field(only=["file"])
        def filename(self) -> str:
            return self.filename()

        @strawberry_django.field(only=["file"])
        def url(self) -> str:
            return _media_url(self.file)

    return FileType


GameFileType = _file_type(GameFile, "GameFileType")
CommentFileType = _file_type(CommentFile, "GameCommentFileType")
PlayedAtFileType = _file_type(PlayedAtFile, "PlayedAtFileType")


@strawberry_django.type(Comment, name="GameCommentType", exclude=["game"])
class GameCommentType:
    author: UserType
    files: list[CommentFileType]


@strawberry_django.type(PlayedAt, exclude=["game"])
class PlayedAtType:
    event: EventType
    files: list[PlayedAtFileType]


def _visible_comments(info):
    comments = Comment.objects.select_related("author").prefetch_related("files")
    return Prefetch(
        "comments",
        queryset=filter_visible_comments(info.context["request"].user, comments),
        to_attr="visible_comments",
    )


@strawberry_django.type(
    Game, exclude=["game_id", "thumbs_up", "favourites", "watchers"]
)
class GameType:
    contributor: UserType
    administration_unit: AdministrationUnitType | None
    tags: list[GameTagType]
    physical_category: PhysicalCategoryType
    mental_category: MentalCategoryType
    location_category: list[LocationCategoryType]
    participant_number_category: list[ParticipantNumberCategoryType]
    participant_age_category: list[ParticipantAgeCategoryType]
    game_length_category: GameLengthCategoryType
    preparation_length_category: PreparationLengthCategoryType
    material_requirement_category: MaterialRequirementCategoryType
    organizers_number_category: OrganizersNumberCategoryType
    files: list[GameFileType]
    played_at: list[PlayedAtType]

    @strawberry_django.field(prefetch_related=[_visible_comments])
    def comments(self) -> list[GameCommentType]:
        return self.visible_comments

    @strawberry_django.field(
        annotate={"thumbs_up_count": Count("thumbs_up", distinct=True)}
    )
    def thumbs_up_count(self) -> int:
        return self.thumbs_up_count

    @strawberry_django.field(
        annotate={"favourites_count": Count("favourites", distinct=True)}
    )
    def favourites_count(self) -> int:
        return self.favourites_count

    @strawberry_django.field(only=["id"])
    def url(self) -> str:
        return f"{settings.FULL_HOSTNAME}{self.get_absolute_url()}"


@strawberry.type
class GameBookCategoryType:
    field: str = strawberry.field(description="The game field that takes the slug.")
    slug: str
    name: str
    description: str
    emoji: str


@strawberry.type
class Query:
    @strawberry.field(
        description="Game book (sborník) games: texts, categories and tags, files, comments, events they were played at."
    )
    def games(
        self,
        info: strawberry.types.Info,
        filters: JSON | None = None,
        ordering: list[str] | None = None,
        limit: int = 100,
        offset: int = 0,
        search: Annotated[
            str | None,
            strawberry.argument(description="Full-text search in the game's texts."),
        ] = None,
    ) -> list[GameType]:
        if search:
            filters = {
                **(filters or {}),
                "id__in": Game.objects.search(search).values("id"),
            }
        return list_rows(info, "games", filters, ordering, limit, offset)

    @strawberry.field(description="One game book game by id; same type as `games`.")
    def game(self, info: strawberry.types.Info, game_id: int) -> GameType | None:
        return _permitted(info, Game).filter(id=game_id).first()

    @strawberry.field(
        description="Game book categories and tags, with the slugs the game_book_* write tools take per game field."
    )
    def game_book_categories(
        self, field: str | None = None, limit: int = 100, offset: int = 0
    ) -> list[GameBookCategoryType]:
        categories = [
            GameBookCategoryType(
                field=game_field.name,
                slug=category.slug,
                name=category.name,
                description=category.description,
                emoji=category.emoji,
            )
            for game_field in CATEGORY_FIELDS
            if field in (None, game_field.name)
            for category in game_field.related_model.objects.all()
        ]
        return categories[offset : offset + limit]
