from common.policies import EVERYONE, AppPolicy, register
from cookbook.policies import IS_EDITING_CHEF
from cookbook_categories.models import RecipeTag
from django.apps import apps


class CookbookCategoryPolicy(AppPolicy):
    """Fixed lists for everyone; the admin only shows them."""

    can_view_all_rows = (EVERYONE,)
    can_admin_edit = False


@register(RecipeTag)
class RecipeTagPolicy(CookbookCategoryPolicy):
    """Cookbook editors add tags in the app."""

    can_add = can_change = can_delete = (IS_EDITING_CHEF,)


register(
    *(
        model
        for model in apps.get_app_config("cookbook_categories").get_models()
        if model is not RecipeTag
    )
)(CookbookCategoryPolicy)
