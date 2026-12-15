from django.db import migrations
from nest_boxes.help_content import reload_help


def reload(apps, schema_editor):
    """Back to the shipped help, now that only budkaři manage areas."""
    reload_help(
        apps.get_model("nest_boxes", "HelpArticle"),
        apps.get_model("nest_boxes", "HelpImage"),
    )


class Migration(migrations.Migration):
    dependencies = [
        ("nest_boxes", "0008_load_help"),
    ]

    operations = [
        migrations.RunPython(reload, migrations.RunPython.noop),
    ]
