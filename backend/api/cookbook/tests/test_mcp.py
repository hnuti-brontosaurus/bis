"""The cookbook's MCP roots (`cookbook/mcp_schema.py`) and write tools
(`cookbook/mcp.py`)."""

import base64

import pytest
from bis.tests.test_mcp_datasets import every_field
from bis.tests.test_mcp_visibility import make_bot
from common.policies import policy
from cookbook.models.cart import Cart
from cookbook.models.ingredients import Ingredient
from cookbook.models.recipes import Recipe, RecipeComment, RecipeNote, RecipePhoto
from django.test import RequestFactory
from graphql import get_named_type
from strawberry.utils.str_converters import to_camel_case

from .conftest import _png_bytes

ROOTS = ["recipes", "ingredients", "chefs", "cookbook_categories"]


@pytest.fixture
def schema(db):
    # bis.mcp_schema pulls in api.urls, whose filters query the DB on import
    from bis.mcp_schema import schema

    return schema


def _request(user):
    request = RequestFactory().get("/mcp")
    request.user = user
    return request


@pytest.fixture
def run(schema):
    def _run(user, query):
        context = {"request": _request(user), "_export": False, "_export_qs": {}}
        result = schema.execute_sync(query, context_value=context)
        assert result.errors is None, result.errors
        return result.data

    return _run


@pytest.fixture
def tools():
    from cookbook.mcp import CookbookTools

    return lambda user: CookbookTools(request=_request(user))


@pytest.fixture
def public_recipe(recipe, other_chef_user):
    recipe.is_public = True
    recipe.save()
    RecipeComment.objects.create(recipe=recipe, user=other_chef_user, comment="Dobré")
    return recipe


@pytest.fixture
def private_recipe(other_chef, difficulty, required_time):
    return Recipe.objects.create(
        name="Private",
        chef=other_chef,
        difficulty=difficulty,
        required_time=required_time,
    )


@pytest.mark.parametrize("root", ROOTS)
@pytest.mark.usefixtures("core_data_for_everyone")
def test_root_resolves_every_field(
    schema, run, public_recipe, allergens, ingredient, root
):
    ingredient.allergens.add(allergens["gluten"])
    bot = make_bot("chatbot@example.com", sees_personal_data=True)
    name = to_camel_case(root)
    row_type = get_named_type(schema._schema.query_type.fields[name].type)

    data = run(bot, f"{{ {name} {{ {every_field(row_type, depth=2)} }} }}")

    assert data[name]


def test_amount_is_per_one_serving_in_the_schema(schema):
    from bis.mcp_roots import root_sdl

    assert "Amount for ONE serving" in root_sdl(schema, ["recipes"])


def _recipe_ids(run, user, query="{ recipes { id } }"):
    return {int(row["id"]) for row in run(user, query)["recipes"]}


def test_recipe_visibility_per_role(
    run,
    public_recipe,
    private_recipe,
    chef_user,
    other_chef_user,
    editor,
    editor_user,
    non_chef_user,
):
    everyone = {public_recipe.id, private_recipe.id}

    assert _recipe_ids(run, non_chef_user) == {public_recipe.id}
    assert _recipe_ids(run, chef_user) == {public_recipe.id}
    assert _recipe_ids(run, other_chef_user) == everyone
    assert _recipe_ids(run, editor_user) == everyone
    assert run(chef_user, f"{{ recipe(recipeId: {private_recipe.id}) {{ id }} }}") == {
        "recipe": None
    }


def test_nested_relations_hide_private_recipes(
    run, public_recipe, private_recipe, chef_user
):
    public_recipe.original = private_recipe
    public_recipe.save()

    data = run(chef_user, "{ chefs { name recipes { id } } }")
    recipes = {row["name"]: row["recipes"] for row in data["chefs"]}
    original = run(chef_user, "{ recipes { original { id } } }")

    assert recipes == {"Chef Tester": [{"id": str(public_recipe.id)}]}
    assert original == {"recipes": [{"original": None}]}


def test_private_comment_reaches_only_writer_author_and_editors(
    run, public_recipe, chef_user, other_chef_user, editor, editor_user, non_chef_user
):
    RecipeComment.objects.create(
        recipe=public_recipe,
        user=other_chef_user,
        comment="Jen pro tebe",
        is_public=False,
    )
    query = "{ recipes { comments { comment } } }"

    def comments(user):
        [recipe] = run(user, query)["recipes"]
        return sorted(row["comment"] for row in recipe["comments"])

    assert comments(non_chef_user) == ["Dobré"]
    assert comments(other_chef_user) == ["Dobré", "Jen pro tebe"]
    assert comments(chef_user) == ["Dobré", "Jen pro tebe"]
    assert comments(editor_user) == ["Dobré", "Jen pro tebe"]


def test_hidden_authors_stay_hidden(
    run, monkeypatch, public_recipe, chef_user, other_chef_user
):
    from cookbook import policies

    monkeypatch.setitem(
        policies.HIDDEN_AUTHORS, other_chef_user.email, [chef_user.email]
    )

    assert _recipe_ids(run, other_chef_user) == set()
    data = run(other_chef_user, "{ chefs { recipes { id } } }")
    assert all(row["recipes"] == [] for row in data["chefs"])


@pytest.mark.parametrize(
    "filters",
    [
        '{comments__comment: "x"}',
        '{chef__recipes__name: "Private"}',
        '{original__name: "Private"}',
    ],
)
def test_filters_cannot_reach_hidden_rows(schema, public_recipe, chef_user, filters):
    context = {"request": _request(chef_user), "_export": False, "_export_qs": {}}

    result = schema.execute_sync(
        f"{{ recipes(filters: {filters}) {{ id }} }}", context_value=context
    )

    assert "is not exposed" in result.errors[0].message


def test_bot_sees_no_one_elses_notes_or_cart(recipe, other_chef_user):
    RecipeNote.objects.create(recipe=recipe, user=other_chef_user, note="<p>x</p>")
    Cart.objects.create(user=other_chef_user)
    bot = make_bot("bot@example.com")

    assert not policy(bot, RecipeNote, "mcp").filter_visible().exists()
    assert not policy(bot, Cart, "mcp").filter_visible().exists()


def test_chef_email_is_personal(schema, recipe):
    bot = make_bot("bot@example.com")
    context = {"request": _request(bot), "_export": False, "_export_qs": {}}

    result = schema.execute_sync("{ chefs { email } }", context_value=context)

    assert "personal data" in result.errors[0].message


def test_categories_give_the_ids_the_tools_take(run, chef_user, unit, tag):
    data = run(chef_user, '{ cookbookCategories(field: "unit_id") { field id slug } }')

    assert data == {
        "cookbookCategories": [{"field": "unit_id", "id": unit.id, "slug": "spoon"}]
    }


@pytest.fixture
def recipe_input(difficulty, required_time, tag, unit, ingredient):
    return {
        "name": "Polévka",
        "difficulty_id": difficulty.id,
        "required_time_id": required_time.id,
        "tag_ids": [tag.id],
        "default_servings": 4,
        "ingredients": [
            {"ingredient_id": ingredient.id, "unit_id": unit.id, "amount": 0.5},
            {"ingredient_id": ingredient.id, "unit_id": unit.id, "amount": 2},
        ],
        "steps": [{"name": "Uvař", "description": "<p>Uvař</p><script>x</script>"}],
    }


def test_chef_creates_a_private_recipe(tools, chef, chef_user, recipe_input):
    result = tools(chef_user).cookbook_create_recipe(recipe_input)

    recipe = Recipe.objects.get(id=result["id"])
    assert result["is_public"] is False
    assert result["url"].endswith(f"/kucharka/recept/{recipe.id}/")
    assert recipe.chef == chef
    assert recipe.created_by == chef_user
    assert [row.amount for row in recipe.ingredients.all()] == [0.5, 2]
    assert [row.order for row in recipe.ingredients.all()] == [0, 1]
    assert recipe.steps.get().description == "<p>Uvař</p>"


def test_non_chef_is_told_to_create_a_chef_profile(tools, non_chef_user, recipe_input):
    result = tools(non_chef_user).cookbook_create_recipe(recipe_input)

    assert "chef profile" in result
    assert "/kucharka/ucet/" in result
    assert not Recipe.objects.exists()


def test_chef_cannot_create_for_another_chef(
    tools, chef, chef_user, other_chef, recipe_input
):
    result = tools(chef_user).cookbook_create_recipe(
        {**recipe_input, "chef_id": other_chef.id}
    )

    assert result.startswith("Error:")
    assert not Recipe.objects.exists()


def test_validation_errors_are_readable(tools, chef, chef_user, recipe_input):
    recipe_input["ingredients"][1]["amount"] = "hodně"
    del recipe_input["name"]

    result = tools(chef_user).cookbook_create_recipe(recipe_input)

    lines = result.splitlines()
    assert lines[0] == "Error:"
    assert any(line.startswith("name: ") for line in lines)
    assert any(line.startswith("ingredients[1].amount: ") for line in lines)


def test_public_recipe_needs_photo_intro_and_sources(
    tools, chef, chef_user, recipe_input
):
    result = tools(chef_user).cookbook_create_recipe(
        {**recipe_input, "is_public": True}
    )

    assert {line.split(":")[0] for line in result.splitlines()[1:]} == {
        "photos",
        "intro",
        "sources",
    }


def test_validate_only_writes_nothing(tools, chef, chef_user, recipe, recipe_input):
    result = tools(chef_user).cookbook_create_recipe(recipe_input, validate_only=True)
    update = tools(chef_user).cookbook_update_recipe(
        recipe.id, {"name": "Jiné"}, validate_only=True
    )
    ingredient = tools(chef_user).cookbook_create_ingredient(
        "mrkev", validate_only=True
    )

    assert result == update == ingredient == "Valid, nothing was saved."
    assert Recipe.objects.get().name == "Test recipe"
    assert not Ingredient.objects.filter(name="Mrkev").exists()


def test_validate_only_still_reports_errors(tools, chef, chef_user, recipe):
    result = tools(chef_user).cookbook_update_recipe(
        recipe.id, {"name": ""}, validate_only=True
    )

    assert result.startswith("Error:\nname: ")


def test_update_permissions(
    tools,
    recipe,
    chef_user,
    other_chef,
    other_chef_user,
    editor,
    editor_user,
    non_chef_user,
):
    assert (
        tools(non_chef_user)
        .cookbook_update_recipe(recipe.id, {"name": "x"})
        .startswith("Error:")
    )
    assert (
        tools(other_chef_user)
        .cookbook_update_recipe(recipe.id, {"name": "x"})
        .startswith("Error:")
    )
    assert tools(chef_user).cookbook_update_recipe(recipe.id, {"name": "Moje"})[
        "id"
    ] == (recipe.id)
    assert tools(editor_user).cookbook_update_recipe(recipe.id, {"name": "Editor"})[
        "id"
    ] == (recipe.id)
    recipe.refresh_from_db()
    assert recipe.name == "Editor"


def test_update_replaces_a_given_list(tools, recipe, chef_user, unit, ingredient):
    kept = recipe.ingredients.get()

    tools(chef_user).cookbook_update_recipe(
        recipe.id,
        {
            "ingredients": [
                {
                    "id": kept.id,
                    "ingredient_id": ingredient.id,
                    "unit_id": unit.id,
                    "amount": 3,
                },
                {"ingredient_id": ingredient.id, "unit_id": unit.id, "amount": 1},
            ]
        },
    )

    assert [(row.id == kept.id, row.amount) for row in recipe.ingredients.all()] == [
        (True, 3),
        (False, 1),
    ]
    assert recipe.steps.count() == 1


def test_photo_is_appended_by_the_owner_only(
    tools, recipe, chef_user, other_chef_user, other_chef
):
    image = base64.b64encode(_png_bytes()).decode()

    denied = tools(other_chef_user).cookbook_add_recipe_photo(recipe.id, image, "png")
    added = tools(chef_user).cookbook_add_recipe_photo(recipe.id, image, "png")

    assert denied.startswith("Error:")
    assert added["order"] == 1
    assert RecipePhoto.objects.filter(parent=recipe).count() == 2


def test_publishing_after_adding_a_photo(tools, chef, chef_user, recipe_input):
    created = tools(chef_user).cookbook_create_recipe(
        {**recipe_input, "intro": "<p>Úvod</p>", "sources": "<p>Babička</p>"}
    )
    image = base64.b64encode(_png_bytes()).decode()
    tools(chef_user).cookbook_add_recipe_photo(created["id"], image, "png")

    result = tools(chef_user).cookbook_update_recipe(created["id"], {"is_public": True})

    assert result["is_public"] is True


def test_chefs_create_ingredients(tools, chef_user, chef, non_chef_user, ingredient):
    denied = tools(non_chef_user).cookbook_create_ingredient("mrkev")
    duplicate = tools(chef_user).cookbook_create_ingredient("  cUKR ")
    created = tools(chef_user).cookbook_create_ingredient("mrkev")

    assert denied.startswith("Error:")
    assert duplicate == "Error:\nname: Surovina s tímto názvem už existuje."
    assert Ingredient.objects.get(id=created["id"]).name == "Mrkev"
