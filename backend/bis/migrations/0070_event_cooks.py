from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("bis", "0069_is_bot_help_text"),
    ]

    operations = [
        migrations.AddField(
            model_name="event",
            name="cooks",
            field=models.ManyToManyField(
                blank=True,
                related_name="events_where_was_cook",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
