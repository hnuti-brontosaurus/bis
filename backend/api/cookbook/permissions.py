"""The cookbook's policies, `cookbook.policies`, applied to the REST API."""

from common.policies import policy_of
from cookbook.models.recipes import Recipe
from rest_framework.permissions import SAFE_METHODS, BasePermission


class CookbookAccessPermission(BasePermission):
    """Reads are what `get_queryset` leaves, see `CookbookViewSetMixin`."""

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        if view.action == "create":
            return view.policy().has_add_permission(data=request.data)
        return request.user.is_authenticated

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True
        if view.action == "duplicate":
            return policy_of(request, Recipe).may_write()
        if view.action == "destroy":
            return view.policy().has_delete_permission(obj)
        return view.policy().has_change_permission(obj, data=request.data)


class CookbookViewSetMixin:
    permission_classes = [CookbookAccessPermission]

    def policy(self):
        return policy_of(self.request, self.serializer_class.Meta.model)

    def get_queryset(self):
        return self.policy().filter_visible(super().get_queryset())
