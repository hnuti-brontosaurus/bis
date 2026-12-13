from django.db import migrations

HTML_FIELDS = ("goal", "motivation", "description", "material", "notes")


def sanitize(apps, schema_editor):
    """The games were written in TinyMCE; keep only what the game book's
    editor writes, as the API does on every save."""
    from api.gamebook.serializers import GamebookHTMLField

    field = GamebookHTMLField(allow_blank=True)
    Game = apps.get_model("gamebook", "Game")
    games = list(Game.objects.all())
    for game in games:
        for name in HTML_FIELDS:
            setattr(game, name, field.to_internal_value(getattr(game, name)))
    Game.objects.bulk_update(games, HTML_FIELDS)


class Migration(migrations.Migration):
    dependencies = [("gamebook", "0017_remove_is_hidden_is_draft")]

    operations = [migrations.RunPython(sanitize, migrations.RunPython.noop)]
