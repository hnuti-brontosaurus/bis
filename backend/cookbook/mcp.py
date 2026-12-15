"""MCP write tools of the cookbook (kuchařka); reads go through `query`.

Each tool calls the cookbook's REST viewset itself, as the signed-in user, so
validation, permissions and side effects (Groq enrichment of a new
ingredient, HTML sanitising) cannot differ from the API's.
"""

from api.cookbook.views.cookbook import (
    IngredientViewSet,
    RecipePhotoViewSet,
    RecipeViewSet,
)
from common.policies import policy
from cookbook.models.recipes import Recipe, RecipePhoto
from django.conf import settings
from django.db.models import Max
from django.db.models.functions import Coalesce
from mcp_server import MCPToolset
from rest_framework.test import APIRequestFactory, force_authenticate

NO_CHEF = (
    "Error: creating recipes needs a chef profile. Create one in the cookbook,"
    f" {settings.FULL_HOSTNAME}/kucharka/ucet/, then try again."
)
CHILD_LISTS = ("ingredients", "steps", "tips")


class _Validated(Exception):
    """Raised in place of saving, so a dry run passes every check and writes
    nothing."""


def _dry_run(viewset):
    class DryRun(viewset):
        def perform_create(self, serializer):
            raise _Validated

        def perform_update(self, serializer):
            raise _Validated

    return DryRun


def _error_lines(errors, path=""):
    if isinstance(errors, dict):
        for key, value in errors.items():
            nested = path if key == "non_field_errors" else f"{path}.{key}".lstrip(".")
            yield from _error_lines(value, nested)
    elif isinstance(errors, list) and not all(isinstance(e, str) for e in errors):
        for index, item in enumerate(errors):
            yield from _error_lines(item, f"{path}[{index}]")
    else:
        message = " ".join(errors) if isinstance(errors, list) else errors
        yield f"{path}: {message}" if path else message


def _created_recipe(data):
    return {
        "id": data["id"],
        "url": settings.FULL_HOSTNAME + Recipe(id=data["id"]).get_absolute_url(),
        "is_public": data["is_public"],
    }


def _outcome(response, result):
    if response is None:
        return "Valid, nothing was saved."
    if response.status_code == 400:
        return "Error:\n" + "\n".join(_error_lines(response.data))
    if response.status_code >= 300:
        return f"Error: {response.data['detail']}"
    return result(response.data)


def _with_orders(data):
    """Rows of a recipe's lists are ordered by their position unless given."""
    for name in CHILD_LISTS:
        for index, row in enumerate(data.get(name) or []):
            row.setdefault("order", index)
    return data


class CookbookTools(MCPToolset):
    def cookbook_create_recipe(
        self, recipe: dict, validate_only: bool = False
    ) -> dict | str:
        """Create a cookbook recipe as the signed-in chef. It is private
        (is_public false) unless the user asks to publish it.

        Look up ids first: `cookbookCategories` for difficulty_id,
        required_time_id, tag_ids and unit_id, `ingredients` for
        ingredient_id (create a missing one with cookbook_create_ingredient).

        recipe: {name (max 31 chars), difficulty_id, required_time_id,
        tag_ids, intro, sources, default_servings, servings_note,
        difficulty_note, is_public,
        ingredients: [{ingredient_id, unit_id, amount, part, is_optional, comment}],
        steps: [{name, description, is_optional}], tips: [{name, description}]}.
        amount is for ONE serving: divide the source's quantities by its
        servings. Texts are HTML (p, br, strong, em, ul, ol, li, a). Rows are
        ordered as listed; `part` names a group of ingredients (all or none).
        A public recipe needs intro, sources and a photo, so add the photo
        with cookbook_add_recipe_photo before publishing.

        validate_only: check everything, save nothing.
        """
        user = self.request.user
        if not policy(user, Recipe, "mcp").may_write():
            return NO_CHEF
        data = _with_orders({"chef_id": user.chef.id, **recipe})
        response = self._call(RecipeViewSet, "post", "create", data, validate_only)
        return _outcome(response, _created_recipe)

    def cookbook_update_recipe(
        self, recipe_id: int, changes: dict, validate_only: bool = False
    ) -> dict | str:
        """Change a cookbook recipe: the chef's own, or any for an editor.

        changes: only the fields to change, as in cookbook_create_recipe.
        A list given (ingredients, steps, tips, tag_ids) replaces the whole
        list: query the recipe first and keep each row's `id`, rows left out
        are deleted. Publish (is_public true) only when the user asks.

        validate_only: check everything, save nothing.
        """
        response = self._call(
            RecipeViewSet,
            "patch",
            "partial_update",
            _with_orders(changes),
            validate_only,
            id=recipe_id,
        )
        return _outcome(response, _created_recipe)

    def cookbook_add_recipe_photo(
        self, recipe_id: int, image_base64: str, image_type: str = "jpeg"
    ) -> dict | str:
        """Append a photo to a recipe's gallery; the first photo is the cover.

        image_base64: the image file, base64 encoded.
        image_type: jpeg, png, webp or heic.
        """
        photos = RecipePhoto.objects.filter(parent_id=recipe_id)
        data = {
            "parent_id": recipe_id,
            "order": photos.aggregate(next=Coalesce(Max("order") + 1, 0))["next"],
            "photo": f"data:image/{image_type};filename=photo;base64,{image_base64}",
        }
        response = self._call(RecipePhotoViewSet, "post", "create", data)
        return _outcome(
            response, lambda photo: {"id": photo["id"], "order": photo["order"]}
        )

    def cookbook_create_ingredient(
        self, name: str, validate_only: bool = False
    ) -> dict | str:
        """Create a cookbook ingredient; any chef may. Search `ingredients`
        first, names are unique. Its state, category, allergens and weights
        are estimated automatically.

        name: at most 31 characters, singular, e.g. "hladká mouka".
        validate_only: check everything, save nothing.
        """
        response = self._call(
            IngredientViewSet, "post", "create", {"name": name}, validate_only
        )
        return _outcome(
            response, lambda created: {"id": created["id"], "name": created["name"]}
        )

    def _call(self, viewset, method, action, data, validate_only=False, **kwargs):
        if validate_only:
            viewset = _dry_run(viewset)
        request = getattr(APIRequestFactory(), method)(
            "/",
            data,
            format="json",
            secure=self.request.is_secure(),
            HTTP_HOST=self.request.get_host(),
        )
        force_authenticate(request, user=self.request.user)
        request.via_mcp = True
        try:
            return viewset.as_view({method: action})(request, **kwargs)
        except _Validated:
            return None
