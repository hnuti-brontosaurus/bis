import django_filters
from gamebook.models import Game
from gamebook_categories.models import BaseCategory

CATEGORY_FIELDS = [
    field.name
    for field in Game._meta.get_fields()
    if field.is_relation and issubclass(field.related_model, BaseCategory)
]

ORDERINGS = {
    "newest": ("-created_at", "-id"),
    "favourite": ("-favourites_count", "-id"),
}


class SlugInFilter(django_filters.BaseInFilter, django_filters.CharFilter):
    pass


def _by_slugs(queryset, name, slugs):
    # a subquery rather than a join, so a many-to-many filter needs no distinct
    return queryset.filter(
        id__in=Game.objects.filter(**{f"{name}__slug__in": slugs}).values("id")
    )


class GameFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(method="filter_search")
    order = django_filters.ChoiceFilter(
        choices=[(key, key) for key in ORDERINGS], method="filter_order"
    )
    mine = django_filters.BooleanFilter(method="filter_mine")
    favourite = django_filters.BooleanFilter(method="filter_favourite")
    is_original = django_filters.BooleanFilter()
    created_after = django_filters.DateFilter("created_at__date", lookup_expr="gte")
    created_before = django_filters.DateFilter("created_at__date", lookup_expr="lte")
    contributor = django_filters.NumberFilter("contributor_id")
    administration_unit = django_filters.NumberFilter("administration_unit_id")

    class Meta:
        model = Game
        fields = []

    def filter_search(self, queryset, name, text):
        return queryset.search(text)

    def filter_order(self, queryset, name, order):
        return queryset.order_by(*ORDERINGS[order])

    def _of_user(self, queryset, value, lookup):
        if not value:
            return queryset
        user = self.request.user
        if not user.is_authenticated:
            return queryset.none()
        return queryset.filter(**{lookup: user})

    def filter_mine(self, queryset, name, value):
        return self._of_user(queryset, value, "contributor")

    def filter_favourite(self, queryset, name, value):
        return self._of_user(queryset, value, "favourites")


GameFilter.base_filters.update(
    {name: SlugInFilter(field_name=name, method=_by_slugs) for name in CATEGORY_FIELDS}
)
