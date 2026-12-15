from common.policies import EVERYONE, AppPolicy, register
from django.apps import apps


@register(*apps.get_app_config("gamebook_categories").get_models())
class GamebookCategoryPolicy(AppPolicy):
    can_view_all_rows = (EVERYONE,)
