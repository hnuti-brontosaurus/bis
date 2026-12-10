from django.apps import AppConfig


class CategoriesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "gamebook_categories"
    verbose_name = "Kategorie sborníku her"

    def ready(self):
        import gamebook_categories.signals  # noqa

    class Meta:
        verbose_name_plural = "Kategorie sborníku her"
