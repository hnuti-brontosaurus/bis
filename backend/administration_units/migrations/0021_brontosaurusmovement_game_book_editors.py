from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("administration_units", "0020_unit_nest_box_managers"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="brontosaurusmovement",
            name="game_book_editors",
            field=models.ManyToManyField(
                blank=True,
                help_text="Upravují a ověřují všechny programy ve sborníku",
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
