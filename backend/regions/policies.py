from common.policies import CategoryPolicy, register
from django.apps import apps

register(*apps.get_app_config("regions").get_models())(CategoryPolicy)
