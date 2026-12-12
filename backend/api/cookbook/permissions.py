"""Cookbook access rules — visibility and write permissions in one place.

Visibility (reads / list filtering):
  * Ingredient, Article: visible to everyone.
  * Chef: editors see all; everyone else sees only chefs with at least one
    `is_public` recipe, plus the viewer's own chef row.
  * Recipe: editors see all; chefs see is_public + own; others see is_public.
    On top of that, a viewer in `HIDDEN_AUTHORS` never sees the listed
    authors' recipes, editor or not.
  * Menu:   editors see all; chefs see is_shared + own; others see is_shared.
  * Recipe comment: on a visible recipe, public ones to everyone; a private
    one only to its writer, the recipe's author and editors.
  * Recipe note: only to its writer.

Writes:
  * Chef: a user creates / edits only their own chef row; never deletes.
  * Ingredient: any chef can create / edit / delete. The DB PROTECTs deletion
    of ingredients still referenced by a recipe.
  * Recipe: chef creates / edits / deletes own; editor edits / deletes any
    and alone hands a recipe to another chef.
    Any chef duplicates a recipe they can read, into their own.
  * Menu: chef creates / edits / deletes own; editor edits / deletes any.
  * Recipe / ingredient / step / tip photo: created by whoever may edit the recipe.
  * Article: editors edit; nobody creates or deletes, see `ArticleViewSet`.
  * Article image: editors upload; the article save deletes it.
  * Recipe tag: editors create, in an existing group; the rest is admin work.
  * Recipe comment: any signed-in user writes, chef or not; its writer, the
    recipe's author and editors delete; nobody edits.
  * Recipe note: any signed-in user keeps one per recipe, and edits only it.
  * Comment / note photo: created by the comment's / note's writer.

The viewset wires this in via `CookbookViewSetMixin`, which both sets
`permission_classes` and applies `filter_visible` in `get_queryset`.
"""

from cookbook.models.articles import Article, ArticleImage
from cookbook.models.chefs import Chef
from cookbook.models.ingredients import Ingredient
from cookbook.models.menus import Menu
from cookbook.models.recipes import (
    Recipe,
    RecipeComment,
    RecipeCommentPhoto,
    RecipeIngredientPhoto,
    RecipeNote,
    RecipeNotePhoto,
    RecipePhoto,
    RecipeStepPhoto,
    RecipeTipPhoto,
)
from cookbook_categories.models import (
    Allergen,
    IngredientCategory,
    RecipeDifficulty,
    RecipeRequiredTime,
    RecipeTag,
    Unit,
)
from django.db.models import Q
from rest_framework.permissions import SAFE_METHODS, BasePermission

PHOTO_MODELS = (RecipePhoto, RecipeIngredientPhoto, RecipeStepPhoto, RecipeTipPhoto)

HIDDEN_AUTHORS = {
    "kiki.suldovska@gmail.com": ["marketa.tumova28@gmail.com"],
}


def can_delete_comment(user, comment):
    if not user.is_authenticated:
        return False
    return (
        user.is_editor
        or comment.user_id == user.id
        or comment.recipe.chef.user_id == user.id
    )


def _photo_parent(request, model):
    """The photo endpoints only create, so the parent comes from the request."""
    parent_id = str(request.data.get("parent_id"))
    if not parent_id.isdigit():
        return None
    return model.parent.field.related_model.objects.filter(id=parent_id).first()


def hidden_author_emails(user):
    if not user.is_authenticated or not user.email:
        return []
    return HIDDEN_AUTHORS.get(user.email.lower(), [])


class CookbookAccessPermission(BasePermission):
    @staticmethod
    def _matches(request, obj, field, expected):
        if obj is not None:
            return getattr(obj, field) == expected
        value = request.data.get(field)
        return value is not None and str(value) == str(expected)

    @classmethod
    def filter_visible(cls, request, queryset):
        model = queryset.model
        user = request.user

        if model in (
            Article,
            Ingredient,
            Allergen,
            IngredientCategory,
            RecipeDifficulty,
            RecipeRequiredTime,
            RecipeTag,
            Unit,
        ):
            return queryset

        if model is RecipeNote:
            if not user.is_authenticated:
                return queryset.none()
            return queryset.filter(user_id=user.id)

        if model is RecipeComment:
            recipes = cls.filter_visible(request, Recipe.objects.all())
            queryset = queryset.filter(recipe__in=recipes)
            if not user.is_authenticated:
                return queryset.filter(is_public=True)
            if user.is_editor:
                return queryset
            return queryset.filter(
                Q(is_public=True)
                | Q(user_id=user.id)
                | Q(recipe__chef__user_id=user.id)
            )

        if model is Recipe:
            queryset = queryset.exclude(
                chef__user__email__in=hidden_author_emails(user)
            )

        if user.is_authenticated and user.is_editor:
            return queryset

        if model is Chef:
            # Show chefs with at least one recipe the viewer can see, plus
            # the viewer's own chef row. Non-chefs only see "public-author"
            # chefs.
            visible_authors = Chef.objects.filter(recipes__is_public=True)
            if user.is_authenticated and user.is_chef:
                return queryset.filter(Q(id__in=visible_authors) | Q(id=user.chef.id))
            return queryset.filter(id__in=visible_authors)

        if model is Recipe:
            if user.is_authenticated and user.is_chef:
                return queryset.filter(Q(is_public=True) | Q(chef_id=user.chef.id))
            return queryset.filter(is_public=True)

        if model is Menu:
            if user.is_authenticated and user.is_chef:
                return queryset.filter(Q(is_shared=True) | Q(user_id=user.id))
            return queryset.filter(is_shared=True)

        return queryset.none()

    def _can_read(self, request, obj):
        model = type(obj)
        user = request.user

        if model is Recipe:
            if obj.chef.user.email in hidden_author_emails(user):
                return False
            if obj.is_public:
                return True
            if user.is_authenticated and user.is_editor:
                return True
            return (
                user.is_authenticated and user.is_chef and obj.chef_id == user.chef.id
            )

        if model is Menu:
            if obj.is_shared:
                return True
            if user.is_authenticated and user.is_editor:
                return True
            return user.is_authenticated and obj.user_id == user.id

        if model is Chef:
            if user.is_authenticated and user.is_editor:
                return True
            if user.is_authenticated and user.is_chef and obj.id == user.chef.id:
                return True
            return obj.recipes.filter(is_public=True).exists()

        # Article, Ingredient and category models are world-readable.
        return True

    def _can_write(self, request, view, obj):
        model = view.serializer_class.Meta.model
        user = request.user
        action = view.action

        if not user or not user.is_authenticated:
            return False

        if model is Chef:
            if action == "destroy":
                return False
            return self._matches(request, obj, "user_id", user.id)

        if model is RecipeComment:
            return obj is None or can_delete_comment(user, obj)

        if model is RecipeNote:
            return obj is None or obj.user_id == user.id

        if model in (RecipeCommentPhoto, RecipeNotePhoto):
            parent = _photo_parent(request, model)
            return parent is not None and parent.user_id == user.id

        if not user.is_chef:
            return False

        if model is Ingredient:
            return True

        if user.is_editor:
            return model in (
                Article,
                ArticleImage,
                Recipe,
                RecipeTag,
                Menu,
                *PHOTO_MODELS,
            )

        if model is Recipe:
            owns = self._matches(request, obj, "chef_id", user.chef.id)
            keeps_chef = "chef_id" not in request.data or self._matches(
                request, None, "chef_id", user.chef.id
            )
            return owns and keeps_chef

        if model in PHOTO_MODELS:
            # Deleting a photo goes through the recipe save.
            parent = _photo_parent(request, model)
            if parent is None:
                return False
            recipe = parent if model is RecipePhoto else parent.recipe
            return recipe.chef_id == user.chef.id

        if model is Menu:
            return self._matches(request, obj, "user_id", user.id)

        return False

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if view.action == "create":
            return self._can_write(request, view, None)
        return True

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return self._can_read(request, obj)
        if view.action == "duplicate":
            return request.user.is_chef and self._can_read(request, obj)
        return self._can_write(request, view, obj)


class CookbookViewSetMixin:
    """Wire `CookbookAccessPermission` into a viewset.

    Sets `permission_classes` and filters the queryset through
    `filter_visible` so list endpoints respect the same visibility rules
    as object-level reads.
    """

    permission_classes = [CookbookAccessPermission]

    def get_queryset(self):
        return CookbookAccessPermission.filter_visible(
            self.request, super().get_queryset()
        )
