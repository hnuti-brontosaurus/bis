from pathlib import Path

from common.policies import registered_models
from django.apps import apps
from django.conf import settings


def test_every_model_has_a_policy():
    root = Path(settings.BASE_DIR)
    missing = {
        model._meta.label
        for model in apps.get_models()
        if root in Path(model._meta.app_config.path).parents
    } - {model._meta.label for model in registered_models()}
    assert not missing, f"Register a policy in the app's policies.py for {missing}"
