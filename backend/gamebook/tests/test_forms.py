from django.forms.models import model_to_dict
from gamebook.forms import GameForm


def form_data(game, **changes):
    data = {
        name: [item.pk for item in value] if isinstance(value, list) else value
        for name, value in model_to_dict(game).items()
        if value is not None
    }
    return {**data, **changes}


def test_editor_hands_the_game_to_another_author(editor, other_user, public_game):
    form = GameForm(
        form_data(public_game, contributor=other_user.email),
        instance=public_game,
        user=editor,
    )

    assert form.is_valid(), form.errors
    assert form.save().contributor == other_user


def test_editor_leaving_the_author_empty_keeps_it(editor, contributor, public_game):
    form = GameForm(
        form_data(public_game, contributor=""), instance=public_game, user=editor
    )

    assert form.is_valid(), form.errors
    assert form.save().contributor == contributor


def test_unknown_author_email_is_an_error(editor, public_game):
    form = GameForm(
        form_data(public_game, contributor="nobody@example.com"),
        instance=public_game,
        user=editor,
    )

    assert form.errors["contributor"] == ["V BISu není účet s tímto e-mailem."]


def test_contributor_cannot_change_the_author(contributor, other_user, public_game):
    form = GameForm(
        form_data(public_game, contributor=other_user.id),
        instance=public_game,
        user=contributor,
    )

    assert form.is_valid(), form.errors
    assert form.save().contributor == contributor
