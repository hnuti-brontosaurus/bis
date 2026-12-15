from common.policies import policy_of
from rest_framework.permissions import BasePermission


def allowed_by(model, check, *args):
    """A permission that asks the model's policy `check(*args)`."""

    class Allowed(BasePermission):
        def has_permission(self, request, view):
            return getattr(policy_of(request, model), check)(*args)

    return Allowed
