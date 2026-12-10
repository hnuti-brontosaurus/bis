"""The cookbook part of the MCP GraphQL schema, merged by `bis.mcp_schema`.

Import it only through `bis.mcp_schema`, see the note there.

Rows follow the cookbook's own rules, `CookbookAccessPermission.filter_visible`,
not BIS roles. A relation that can reach a row the account may not see (a
chef's recipes, a copy's original, a recipe's comments) is a resolver over
`filter_visible`, which also keeps it out of filters and aggregate paths: a
filter through it would reveal the hidden rows.
"""

import strawberry
import strawberry_django
from api.cookbook.permissions import CookbookAccessPermission
from bis.mcp_schema import UserType, _media_url, list_rows, personal
from cookbook.models.chefs import Chef
from cookbook.models.ingredients import Ingredient
from cookbook.models.recipes import (
    Recipe,
    RecipeComment,
    RecipeIngredient,
    RecipeStep,
    RecipeTip,
)
from cookbook_categories.models import (
    Allergen,
    IngredientCategory,
    RecipeDifficulty,
    RecipeRequiredTime,
    RecipeTag,
    Unit,
)
from django.conf import settings
from strawberry import auto
from strawberry.scalars import JSON

PER_SERVING = (
    "Amount for ONE serving: multiply by the servings wanted, e.g. by the"
    " recipe's defaultServings for the recipe as written."
)


def _visible(info, queryset):
    return CookbookAccessPermission.filter_visible(info.context["request"], queryset)


def _photo_urls(root) -> list[str]:
    return [_media_url(photo.photo) for photo in root.photos.all()]


def _photos(description="Photo URLs in gallery order."):
    return strawberry_django.field(
        resolver=_photo_urls, prefetch_related=["photos"], description=description
    )


@strawberry_django.type(RecipeDifficulty, fields=["id", "name", "slug", "order"])
class RecipeDifficultyType:
    pass


@strawberry_django.type(RecipeRequiredTime, fields=["id", "name", "slug", "order"])
class RecipeRequiredTimeType:
    pass


@strawberry_django.type(RecipeTag, fields=["id", "name", "slug", "order", "group"])
class RecipeTagType:
    pass


@strawberry_django.type(Allergen, fields=["id", "name", "slug", "order"])
class AllergenType:
    pass


@strawberry_django.type(IngredientCategory, fields=["id", "name", "slug", "order"])
class IngredientCategoryType:
    pass


@strawberry_django.type(
    Unit, fields=["id", "name", "slug", "order", "abbreviation", "of"]
)
class CookbookUnitType:
    name2: auto = strawberry_django.field(description="Czech form after 2 to 4.")
    name5: auto = strawberry_django.field(description="Czech form after 5 and more.")


@strawberry_django.type(
    Ingredient,
    fields=[
        "id",
        "name",
        "state",
        "g_per_piece",
        "g_per_liter",
        "g_per_serving",
        "reasoning",
        "created_at",
    ],
)
class IngredientType:
    category: IngredientCategoryType
    allergens: list[AllergenType]


@strawberry_django.type(Chef, fields=["id", "name", "is_editor"])
class ChefType:
    email: auto = personal()
    user: UserType

    @strawberry_django.field(only=["photo"])
    def photo_url(self) -> str | None:
        return _media_url(self.photo)

    @strawberry_django.field(description="The chef's recipes this account may see.")
    def recipes(self, info: strawberry.Info) -> list["RecipeType"]:
        return _visible(info, self.recipes.all())


@strawberry_django.type(
    RecipeIngredient, fields=["id", "order", "part", "is_optional", "comment"]
)
class RecipeIngredientType:
    amount: auto = strawberry_django.field(description=PER_SERVING)
    ingredient: IngredientType
    unit: CookbookUnitType
    photos: list[str] = _photos()


@strawberry_django.type(
    RecipeStep, fields=["id", "order", "name", "description", "is_optional"]
)
class RecipeStepType:
    photos: list[str] = _photos()


@strawberry_django.type(RecipeTip, fields=["id", "order", "name", "description"])
class RecipeTipType:
    photos: list[str] = _photos()


@strawberry_django.type(
    RecipeComment, fields=["id", "created_at", "comment", "is_public"]
)
class RecipeCommentType:
    user: UserType
    photos: list[str] = _photos()


@strawberry_django.type(
    Recipe,
    fields=[
        "id",
        "name",
        "intro",
        "sources",
        "servings_note",
        "difficulty_note",
        "is_public",
        "created_at",
        "updated_at",
    ],
    description="A cookbook recipe. Texts are HTML.",
)
class RecipeType:
    default_servings: auto = strawberry_django.field(
        description="Servings the recipe is written for; ingredient amounts are"
        " stored per one serving."
    )
    chef: ChefType
    difficulty: RecipeDifficultyType
    required_time: RecipeRequiredTimeType
    tags: list[RecipeTagType]
    allergens: list[AllergenType] = strawberry_django.field(
        description="Allergens of the ingredients that are not optional."
    )
    ingredients: list[RecipeIngredientType]
    steps: list[RecipeStepType]
    tips: list[RecipeTipType]
    photos: list[str] = _photos("Photo URLs in gallery order, the first is the cover.")

    @strawberry_django.field(only=["id"], description="The recipe in the cookbook.")
    def url(self) -> str:
        return settings.FULL_HOSTNAME + self.get_absolute_url()

    @strawberry_django.field(
        only=["original_id"], description="The recipe this one was copied from."
    )
    def original(self, info: strawberry.Info) -> "RecipeType | None":
        if self.original_id is None:
            return None
        return _visible(info, Recipe.objects.filter(id=self.original_id)).first()

    @strawberry_django.field(description="Comments this account may see.")
    def comments(self, info: strawberry.Info) -> list[RecipeCommentType]:
        return _visible(info, self.comments.all())


DATASETS = {"recipes": Recipe, "ingredients": Ingredient, "cookbook_chefs": Chef}
VISIBILITY = dict.fromkeys(DATASETS.values(), CookbookAccessPermission.filter_visible)

# Write tool field -> the category model whose ids it takes.
CATEGORY_FIELDS = {
    "difficulty_id": RecipeDifficulty,
    "required_time_id": RecipeRequiredTime,
    "tag_ids": RecipeTag,
    "unit_id": Unit,
    "allergen_ids": Allergen,
    "category_id": IngredientCategory,
}


@strawberry.type
class CookbookCategoryType:
    field: str = strawberry.field(
        description="The cookbook_* write tools' field that takes this id."
    )
    id: int
    slug: str
    name: str
    group: str | None = strawberry.field(description="Tag group.")
    abbreviation: str | None = strawberry.field(description="Unit abbreviation.")


def _root(dataset, row_type, description):
    def resolve(
        info: strawberry.Info,
        filters: JSON | None = None,
        ordering: list[str] | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[row_type]:
        return list_rows(info, dataset, filters, ordering, limit, offset)

    return strawberry.field(resolver=resolve, description=description)


@strawberry.type
class Query:
    recipes = _root(
        "recipes",
        RecipeType,
        "Cookbook (kuchařka) recipes: ingredients with amounts per one serving,"
        " steps, tips, tags, photos, chef, comments.",
    )
    ingredients = _root(
        "ingredients",
        IngredientType,
        "Cookbook ingredients (suroviny) with category, allergens and weights.",
    )
    cookbook_chefs = _root(
        "cookbook_chefs", ChefType, "Cookbook chefs (authors) and their recipes."
    )

    @strawberry.field(description="One cookbook recipe by id; same type as `recipes`.")
    def recipe(self, info: strawberry.Info, recipe_id: int) -> RecipeType | None:
        return _visible(info, Recipe.objects.filter(id=recipe_id)).first()

    @strawberry.field(
        description="Cookbook difficulties, required times, tags, units, allergens"
        " and ingredient categories, with the ids the cookbook_* write tools take."
    )
    def cookbook_categories(
        self, field: str | None = None, limit: int = 100, offset: int = 0
    ) -> list[CookbookCategoryType]:
        categories = [
            CookbookCategoryType(
                field=name,
                id=category.id,
                slug=category.slug,
                name=category.name,
                group=getattr(category, "group", None),
                abbreviation=getattr(category, "abbreviation", None),
            )
            for name, model in CATEGORY_FIELDS.items()
            if field in (None, name)
            for category in model.objects.all()
        ]
        return categories[offset : offset + limit]
