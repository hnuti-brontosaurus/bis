import pytest
from administration_units.models import BrontosaurusMovement
from bis.models import User
from categories.models import RoleCategory
from django.core.cache import cache
from django.core.management import call_command
from game_book.models import Game
from game_book_categories.models import (
    GameLengthCategory,
    LocationCategory,
    MaterialRequirementCategory,
    MentalCategory,
    OrganizersNumberCategory,
    ParticipantAgeCategory,
    ParticipantNumberCategory,
    PhysicalCategory,
    PreparationLengthCategory,
)


@pytest.fixture(autouse=True)
def categories(db):
    call_command("create_categories", group="game_book")


@pytest.fixture
def movement(db):
    # BrontosaurusMovement.get() caches the singleton outside the test
    # transaction, and User.update_roles() needs it and the role rows
    cache.delete("brontosaurus_movement")
    for slug in ("director", "game_book_editor"):
        RoleCategory.objects.get_or_create(slug=slug, defaults={"name": slug})
    director = User.objects.create(email="director@example.com")
    yield BrontosaurusMovement.objects.create(
        director=director, finance_director=director
    )
    cache.delete("brontosaurus_movement")


@pytest.fixture
def contributor(movement):
    return User.objects.create(email="contributor@example.com")


@pytest.fixture
def other_user(movement):
    return User.objects.create(email="other@example.com")


@pytest.fixture
def editor(movement):
    user = User.objects.create(email="editor@example.com")
    movement.game_book_editors.add(user)
    return user


def make_game(contributor, name, **fields):
    game = Game.objects.create(
        name=name,
        contributor=contributor,
        is_original=True,
        short_description="Honička přes hranici",
        description="<p>Pašeráci nosí zboží přes hranici.</p>",
        physical_category=PhysicalCategory.objects.first(),
        mental_category=MentalCategory.objects.first(),
        game_length_category=GameLengthCategory.objects.first(),
        preparation_length_category=PreparationLengthCategory.objects.first(),
        material_requirement_category=MaterialRequirementCategory.objects.first(),
        organizers_number_category=OrganizersNumberCategory.objects.first(),
        **fields,
    )
    game.location_category.set(LocationCategory.objects.all()[:1])
    game.participant_number_category.set(ParticipantNumberCategory.objects.all()[:1])
    game.participant_age_category.set(ParticipantAgeCategory.objects.all()[:1])
    return game


@pytest.fixture
def public_game(contributor):
    return make_game(contributor, "Pašeráci", is_public=True)


@pytest.fixture
def private_game(contributor):
    return make_game(contributor, "Rozpracovaná hra")
