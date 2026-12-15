from common.policies import EVERYONE, AppPolicy, register
from cookbook.policies import IS_EDITING_CHEF
from cookbook_categories.models import RecipeTag
from django.apps import apps


@register(*apps.get_app_config("cookbook_categories").get_models())
class CookbookCategoryPolicy(AppPolicy):
    """Fixed lists for everyone; the admin only shows them, and cookbook
    editors add tags in the app."""

    can_view_all_rows = (EVERYONE,)
    can_admin_edit = False

    def may_add(self, obj, data):
        return self.model is RecipeTag and self._granted((IS_EDITING_CHEF,), obj)

    def may_change(self, obj, data):
        return self.may_add(obj, data)

    def may_delete(self, obj):
        return self.may_add(obj, {})
