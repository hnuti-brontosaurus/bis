from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("gamebook", "0018_sanitize_html"),
    ]

    operations = [
        migrations.RemoveField(model_name="game", name="thumbs_up"),
        migrations.RemoveField(model_name="game", name="watchers"),
        migrations.RemoveField(model_name="game", name="is_verified"),
    ]
