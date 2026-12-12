from django import template
from django.conf import settings
from gamebook import permissions
from tinymce.models import HTMLField
from tinymce.widgets import TinyMCE

register = template.Library()


@register.filter
def is_rich_text(field):
    return isinstance(field.field.widget, TinyMCE)


@register.filter
def can_edit_game(user, game):
    return permissions.can_edit_game(user, game)


@register.filter
def can_delete_comment(user, comment):
    return permissions.can_delete_comment(user, comment)


@register.filter
def is_gamebook_editor(user):
    return permissions.is_editor(user)


@register.inclusion_tag("gamebook/sentry.html")
def sentry():
    return {"environment": settings.ENVIRONMENT}


@register.simple_tag(takes_context=True)
def verbose(context, field):
    return context["object"]._meta.get_field(field).verbose_name


@register.inclusion_tag("gamebook/game_fact.html", takes_context=True)
def game_fact(context, field):
    game = context["object"]
    value = getattr(game, field)
    return {
        "name": verbose(context, field),
        "categories": (
            value.all() if game._meta.get_field(field).many_to_many else [value]
        ),
        "note": getattr(game, field.replace("_category", "_note")),
    }


@register.inclusion_tag("gamebook/game_section.html", takes_context=True)
def game_section(context, field):
    game = context["object"]
    return {
        "name": verbose(context, field),
        "value": getattr(game, field),
        "is_html": isinstance(game._meta.get_field(field), HTMLField),
    }


@register.inclusion_tag("gamebook/category_emoji.html")
def category_emoji(c, extra=None):
    return locals()
