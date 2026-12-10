from django.apps import AppConfig


class CategoriesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "gamebook"
    verbose_name = "Sborník her"

    def ready(self):
        import gamebook.signals  # noqa

    class Meta:
        verbose_name_plural = "Sborník her"
