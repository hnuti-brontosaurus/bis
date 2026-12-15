from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("donations", "0025_delete_empty_donors"),
    ]

    operations = [
        migrations.AddField(
            model_name="donor",
            name="do_not_send_donation_confirmation",
            field=models.BooleanField(default=False),
        ),
    ]
