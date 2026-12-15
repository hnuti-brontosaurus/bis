"""A short-lived token for the apps' REST APIs, which the MCP's `api_token`
tool hands to an LLM that can run code with network access, so that it
uploads files and calls the endpoints itself. Its requests are the MCP's
(`source_of`), so the policies apply their "mcp" rules.

It is an OAuth access token with a scope the authorization server does not
offer (`OAUTH2_PROVIDER["SCOPES"]`), so only `issue` makes one, and the MCP
endpoint refuses it. It works only for the apps' APIs, which are made for
anonymous readers, so none of their fields needs hiding from an LLM. A core
endpoint would first need its responses checked against
`bis.data_sensitivity`.
"""

from datetime import timedelta

from django.utils import timezone
from oauth2_provider.contrib.rest_framework import OAuth2Authentication
from oauth2_provider.models import AccessToken
from oauthlib.common import generate_token
from rest_framework.exceptions import AuthenticationFailed

SCOPE = "api"
LIFETIME = timedelta(minutes=60)
APP_APIS = {
    "api.gamebook": "/api/gamebook/",
    "api.cookbook": "/api/cookbook/",
    "api.nest_boxes": "/api/nest_boxes/",
}


def issue(user):
    AccessToken.objects.filter(
        user=user, scope=SCOPE, expires__lt=timezone.now()
    ).delete()
    return AccessToken.objects.create(
        user=user,
        scope=SCOPE,
        token=generate_token(),
        expires=timezone.now() + LIFETIME,
    )


def _is_app_api(view):
    module = type(view).__module__
    return any(module == app or module.startswith(f"{app}.") for app in APP_APIS)


class APITokenAuthentication(OAuth2Authentication):
    def authenticate(self, request):
        authenticated = super().authenticate(request)
        if authenticated is None or authenticated[1].scope != SCOPE:
            return None
        if not _is_app_api(request.parser_context["view"]):
            raise AuthenticationFailed(
                f"The token works only for {', '.join(APP_APIS.values())}."
            )
        request._request.via_mcp = True
        return authenticated


class MCPAuthentication(OAuth2Authentication):
    def authenticate(self, request):
        authenticated = super().authenticate(request)
        if authenticated is None or authenticated[1].scope == SCOPE:
            return None
        return authenticated
