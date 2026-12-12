from django.conf import settings
from django.contrib import admin
from django.utils.safestring import mark_safe
from translation.translate import _


class MyAdminSite(admin.AdminSite):
    site_title = "BIS"
    site_header = mark_safe(
        f'<img src="/backend_static/logo/br_white_right.png" '
        f'style="height: 60px; margin: -5px 0px -5px -35px">{_("admin.header")}</img>'
    )
    index_title = _("admin.subheader")
    empty_value_display = "Nevyplněno"

    def index(self, request, extra_context=None):
        return super().index(
            request, {"build": settings.BUILD, **(extra_context or {})}
        )

    def get_app_list(self, request, app_label=None):
        apps = super().get_app_list(request, app_label)

        apps = [_ for _ in apps if _["app_label"] != "oauth2_provider"]

        order = [
            "administration_units",
            "bis",
            "opportunities",
            "donations",
            "other",
            "categories",
            "regions",
            "nest_boxes",
            "cookbook",
            "cookbook_categories",
            "gamebook",
            "gamebook_categories",
        ]
        apps.sort(key=lambda value: order.index(value["app_label"]))
        return apps
