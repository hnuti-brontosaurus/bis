from django.db import migrations


def fill_is_public(apps, schema_editor):
    for name in ("Game", "Comment"):
        model = apps.get_model("game_book", name)
        model.objects.filter(is_hidden=False).update(is_public=True)
        model.objects.filter(is_hidden=True).update(is_public=False)


class Migration(migrations.Migration):
    dependencies = [
        ("game_book", "0015_game_is_public_comment_is_public"),
    ]

    operations = [migrations.RunPython(fill_is_public, migrations.RunPython.noop)]
