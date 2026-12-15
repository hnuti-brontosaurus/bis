"""Bots used to see and edit everything over the MCP whatever their roles; now
their roles decide, so the two bots get the roles that keep what they use."""

from django.db import migrations

BOT_ROLES = {
    "brontosaurus.bot@gmail.com": ("bis_administrators", "admin"),
    "brontosaurus.chatbot@lomic.cz": ("office_workers", "office_worker"),
}


def give_bots_roles(apps, schema_editor):
    User = apps.get_model("bis", "User")
    BrontosaurusMovement = apps.get_model(
        "administration_units", "BrontosaurusMovement"
    )
    RoleCategory = apps.get_model("categories", "RoleCategory")

    movement = BrontosaurusMovement.objects.first()
    if movement is None:
        return
    for email, (group, role) in BOT_ROLES.items():
        bot = User.objects.filter(email=email, is_bot=True).first()
        if bot is None:
            continue
        getattr(movement, group).add(bot)
        bot.roles.add(*RoleCategory.objects.filter(slug=role))


class Migration(migrations.Migration):
    dependencies = [
        ("bis", "0067_user_do_not_send_after_event_email"),
        ("administration_units", "0021_brontosaurusmovement_gamebook_editors"),
        ("categories", "0021_nest_box_not_cleaned_reason_contents"),
    ]

    operations = [
        migrations.RunPython(give_bots_roles, migrations.RunPython.noop),
    ]
