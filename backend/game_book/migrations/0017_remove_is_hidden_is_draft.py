from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("game_book", "0016_fill_is_public"),
    ]

    operations = [
        migrations.RemoveField(model_name="game", name="is_hidden"),
        migrations.RemoveField(model_name="game", name="is_draft"),
        migrations.RemoveField(model_name="comment", name="is_hidden"),
    ]
