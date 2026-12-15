"""The cookbook's rules, one `AppPolicy` per model.

Rows:
  * Ingredient, Article: everyone; the categories too, see
    `cookbook_categories.policies`.
  * Chef: editors see all; everyone else only chefs with at least one public
    recipe, plus the viewer's own chef row.
  * Recipe: editors see all; chefs public + own; others public. On top of
    that, a viewer in `HIDDEN_AUTHORS` never sees the listed authors' recipes,
    editor or not.
  * Menu: editors see all; chefs shared + own; others shared.
  * Recipe comment: on a visible recipe, public ones to everyone; a private
    one only to its writer, the recipe's author and editors.
  * Recipe note, cart: only to its writer.
  * Anything else: editors.

Writes (an editor writes as one only with a chef profile):
  * Chef: a user creates / edits only their own chef row; never deletes.
  * Ingredient: any chef. The DB PROTECTs deletion of ingredients still
    referenced by a recipe.
  * Recipe: chef creates / edits / deletes own; editor edits / deletes any
    and alone hands a recipe to another chef. Any chef duplicates a recipe
    they can see, into their own.
  * Menu: chef creates / edits / deletes own; editor any.
  * Recipe / ingredient / step / tip photo: whoever may edit the recipe.
  * Article: editors edit; nobody creates or deletes, see `ArticleViewSet`.
  * Article image: editors upload; the article save deletes it.
  * Recipe comment: any signed-in user writes, chef or not; its writer, the
    recipe's author and editors delete; nobody edits.
  * Recipe note: any signed-in user keeps one per recipe, and edits only it.
  * Cart: any signed-in user keeps one.
  * Comment / note photo: the comment's / note's writer.
"""

from common.policies import (
    EVERYONE,
    IS_SIGNED_IN,
    IS_SUPERUSER,
    AppPolicy,
    Grant,
    label,
    register,
)
from cookbook.models.articles import Article, ArticleImage
from cookbook.models.cart import Cart
from cookbook.models.chefs import Chef
from cookbook.models.ingredients import Ingredient
from cookbook.models.menus import Menu
from cookbook.models.recipes import (
    Recipe,
    RecipeComment,
    RecipeCommentPhoto,
    RecipeIngredientPhoto,
    RecipeNote,
    RecipeNotePhoto,
    RecipePhoto,
    RecipeStepPhoto,
    RecipeTipPhoto,
)
from django.apps import apps
from django.db.models import Q

PHOTO_MODELS = (RecipePhoto, RecipeIngredientPhoto, RecipeStepPhoto, RecipeTipPhoto)

HIDDEN_AUTHORS = {
    "kiki.suldovska@gmail.com": ["marketa.tumova28@gmail.com"],
}

IS_CHEF = Grant(lambda user: user.is_authenticated and user.is_chef)
# Superusers are editors too, but writing needs a chef profile.
IS_COOKBOOK_EDITOR = IS_SUPERUSER | Grant(
    lambda user: IS_CHEF.test(user) and user.chef.is_editor
)
IS_EDITING_CHEF = Grant(
    lambda user: IS_CHEF.test(user) and IS_COOKBOOK_EDITOR.test(user)
)


def _sent(data, field, expected):
    value = data.get(field)
    return value is not None and str(value) == str(expected)


def _photo_parent(model, data):
    """The photo endpoints only create, so the parent comes from the request."""
    parent_id = str(data.get("parent_id"))
    if not parent_id.isdigit():
        return None
    return model.parent.field.related_model.objects.filter(id=parent_id).first()


class CookbookPolicy(AppPolicy):
    can_view_all_rows = (IS_COOKBOOK_EDITOR,)


@register(Ingredient)
class IngredientPolicy(CookbookPolicy):
    can_view_all_rows = (EVERYONE,)
    can_add = can_change = can_delete = (IS_CHEF,)


@register(Article)
class ArticlePolicy(CookbookPolicy):
    can_view_all_rows = (EVERYONE,)
    can_change = (IS_EDITING_CHEF,)


@register(ArticleImage)
class ArticleImagePolicy(CookbookPolicy):
    can_add = (IS_EDITING_CHEF,)


@register(Chef)
class ChefPolicy(CookbookPolicy):
    can_add = can_change = (IS_SIGNED_IN.if_editable,)

    @label("Kuchaři s veřejným receptem a vlastní profil")
    def visible_rows(self, queryset):
        authors = Q(id__in=Chef.objects.filter(recipes__is_public=True))
        if IS_CHEF.test(self.user):
            return queryset.filter(authors | Q(id=self.user.chef.id))
        return queryset.filter(authors)

    @label("Jen vlastní profil kuchaře")
    def editable_rows(self, queryset):
        return queryset.filter(user=self.user)

    def may_add(self, obj, data):
        return super().may_add(obj, data) and _sent(data, "user_id", self.user.id)


@register(Recipe)
class RecipePolicy(CookbookPolicy):
    can_add = can_change = can_delete = (IS_EDITING_CHEF, IS_CHEF.if_editable)

    def filter_visible(self, queryset=None):
        rows = super().filter_visible(queryset)
        if self.source == "backend" or not self.user.is_authenticated:
            return rows
        hidden = HIDDEN_AUTHORS.get((self.user.email or "").lower())
        return rows.exclude(chef__user__email__in=hidden) if hidden else rows

    @label("Veřejné recepty a recepty kuchaře")
    def visible_rows(self, queryset):
        if IS_CHEF.test(self.user):
            return queryset.filter(Q(is_public=True) | Q(chef_id=self.user.chef.id))
        return queryset.filter(is_public=True)

    @label("Vlastní recepty")
    def editable_rows(self, queryset):
        return queryset.filter(chef__user=self.user)

    def _own_chef(self, data):
        return IS_CHEF.test(self.user) and _sent(data, "chef_id", self.user.chef.id)

    def may_add(self, obj, data):
        return super().may_add(obj, data) and (
            IS_EDITING_CHEF.test(self.user) or self._own_chef(data)
        )

    def may_change(self, obj, data):
        keeps_chef = "chef_id" not in data or self._own_chef(data)
        return super().may_change(obj, data) and (
            IS_EDITING_CHEF.test(self.user) or keeps_chef
        )

    @label("Psát recepty")
    def may_write(self):
        """Writing recipes, and duplicating one: chefs."""
        return self._decide(lambda: IS_CHEF.test(self.user))

    @label("Upravit všechny recepty a předat recept jinému kuchaři")
    def may_edit_all(self):
        return self._decide(lambda: IS_EDITING_CHEF.test(self.user))


@register(*PHOTO_MODELS)
class RecipePhotoPolicy(CookbookPolicy):
    """Deleting a photo goes through the recipe save."""

    can_add = (IS_EDITING_CHEF, IS_CHEF.if_editable)
    can_change = can_delete = (IS_EDITING_CHEF,)

    @label("Fotky vlastních receptů")
    def editable_rows(self, queryset):
        recipe = "parent" if self.model is RecipePhoto else "parent__recipe"
        return queryset.filter(
            **{f"{recipe}__in": self.of(Recipe).editable_rows(Recipe.objects.all())}
        )

    def may_add(self, obj, data):
        if not super().may_add(obj, data):
            return False
        if IS_EDITING_CHEF.test(self.user):
            return True
        parent = _photo_parent(self.model, data)
        if parent is None:
            return False
        recipe = parent if self.model is RecipePhoto else parent.recipe
        return self.of(Recipe).can_edit_row(recipe)


@register(Menu)
class MenuPolicy(CookbookPolicy):
    can_add = can_change = can_delete = (IS_EDITING_CHEF, IS_CHEF.if_editable)

    @label("Sdílená menu a vlastní menu")
    def visible_rows(self, queryset):
        if IS_CHEF.test(self.user):
            return queryset.filter(Q(is_shared=True) | Q(user=self.user))
        return queryset.filter(is_shared=True)

    @label("Vlastní menu")
    def editable_rows(self, queryset):
        return queryset.filter(user=self.user)

    def may_add(self, obj, data):
        return self._granted((IS_EDITING_CHEF,), obj) or (
            IS_CHEF.test(self.user) and _sent(data, "user_id", self.user.id)
        )


@register(RecipeComment)
class RecipeCommentPolicy(CookbookPolicy):
    can_view_all_rows = ()
    can_add = (IS_SIGNED_IN,)
    can_change = can_delete = (IS_COOKBOOK_EDITOR, IS_SIGNED_IN.if_editable)

    @label("Komentáře u viditelných receptů: veřejné, vlastní a u vlastních receptů")
    def visible_rows(self, queryset):
        queryset = queryset.filter(recipe__in=self.of(Recipe).filter_visible())
        if not self.user.is_authenticated:
            return queryset.filter(is_public=True)
        if IS_COOKBOOK_EDITOR.test(self.user):
            return queryset
        return queryset.filter(
            Q(is_public=True) | Q(user=self.user) | Q(recipe__chef__user=self.user)
        )

    @label("Vlastní komentáře a komentáře u vlastních receptů")
    def editable_rows(self, queryset):
        return queryset.filter(Q(user=self.user) | Q(recipe__chef__user=self.user))


@register(RecipeNote)
class RecipeNotePolicy(CookbookPolicy):
    can_view_all_rows = ()
    can_add = (IS_SIGNED_IN,)
    can_change = can_delete = (IS_SIGNED_IN.if_editable,)

    @label("Jen vlastní poznámky")
    def visible_rows(self, queryset):
        if not self.user.is_authenticated:
            return queryset.none()
        return self.editable_rows(queryset)

    @label("Jen vlastní poznámky")
    def editable_rows(self, queryset):
        return queryset.filter(user=self.user)


@register(Cart)
class CartPolicy(CookbookPolicy):
    """Everyone signed in keeps one shopping list."""

    can_view_all_rows = ()
    can_add = can_change = (IS_SIGNED_IN,)

    @label("Jen vlastní nákupní seznam")
    def visible_rows(self, queryset):
        if not self.user.is_authenticated:
            return queryset.none()
        return queryset.filter(user=self.user)


@register(RecipeCommentPhoto, RecipeNotePhoto)
class WriterPhotoPolicy(CookbookPolicy):
    can_add = can_change = (IS_SIGNED_IN.if_editable,)

    @label("Fotky vlastních komentářů a poznámek")
    def editable_rows(self, queryset):
        return queryset.filter(parent__user=self.user)

    def may_add(self, obj, data):
        parent = _photo_parent(self.model, data)
        return (
            super().may_add(obj, data)
            and parent is not None
            and parent.user_id == self.user.id
        )

    may_change = may_add


_RULED = {
    Cart,
    Ingredient,
    Article,
    ArticleImage,
    Chef,
    Recipe,
    *PHOTO_MODELS,
    Menu,
    RecipeComment,
    RecipeNote,
    RecipeCommentPhoto,
    RecipeNotePhoto,
}
register(
    *(
        model
        for model in apps.get_app_config("cookbook").get_models()
        if model not in _RULED
    )
)(CookbookPolicy)
