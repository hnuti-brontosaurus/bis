from django.db import migrations
from nest_boxes.help_content import reload_help


def reload(apps, schema_editor):
    """The new safety and preparation articles, and the existing ones linking to
    them; the shipped files carry the edits made in production until now."""
    reload_help(
        apps.get_model("nest_boxes", "HelpArticle"),
        apps.get_model("nest_boxes", "HelpImage"),
    )


class Migration(migrations.Migration):
    dependencies = [
        ("nest_boxes", "0010_help_safety"),
    ]

    operations = [
        migrations.RunPython(reload, migrations.RunPython.noop),
    ]
