from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("game_book", "0014_alter_comment_created_at"),
    ]

    operations = [
        migrations.AddField(
            model_name="game",
            name="is_public",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="comment",
            name="is_public",
            field=models.BooleanField(default=True),
        ),
    ]
