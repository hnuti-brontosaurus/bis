from bis.mcp import MCPView
from bis.views import (
    MCPClientRegistrationView,
    OAuthAuthorizationServerMetadataView,
    docs_access,
    docs_ai,
    docs_index,
)
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView
from oauth2_provider.contrib.rest_framework import OAuth2Authentication
from rest_framework.permissions import IsAuthenticated

urlpatterns = [
    # custom authentication
    path("admin/login/", RedirectView.as_view(url="/logout", query_string=True)),
    path("admin/logout/", RedirectView.as_view(url="/logout", query_string=True)),
    path("admin/bis/event/add/", RedirectView.as_view(url="/org/akce/vytvorit")),
    path(
        "admin/opportunities/opportunity/add/",
        RedirectView.as_view(url="/org/prilezitosti/vytvorit"),
    ),
    path("admin/", admin.site.urls),
    path("_rest_framework/", include("rest_framework.urls")),
    path("_nested_admin/", include("nested_admin.urls")),
    path("tinymce/", include("tinymce.urls")),
    path(f"{settings.API_BASE}", include("api.urls")),
    path("stary/", include("old_bis.urls")),
    path("docs/", docs_index, name="docs"),
    path("docs/access/", docs_access, name="docs_access"),
    path("docs/sensitivity/", RedirectView.as_view(url="/docs/access/")),
    path("docs/ai/", docs_ai, name="docs_ai"),
    # OAuth 2.0 Authorization Server Metadata (RFC 8414, required by MCP spec)
    path(
        ".well-known/oauth-authorization-server",
        OAuthAuthorizationServerMetadataView.as_view(),
        name="oauth2_server_metadata",
    ),
    # OAuth2 Provider (django-oauth-toolkit)
    path("o/", include("oauth2_provider.urls", namespace="oauth2_provider")),
    # Dynamic Client Registration (for MCP clients like Claude AI)
    path("o/register/", MCPClientRegistrationView.as_view(), name="oauth2_dcr"),
    # MCP Server endpoint (superusers only)
    path(
        "mcp",
        MCPView.as_view(
            permission_classes=[IsAuthenticated],
            authentication_classes=[OAuth2Authentication],
        ),
        name="mcp_server_streamable_http_endpoint",
    ),
]

if settings.ENVIRONMENT in ("local", "testing"):
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += [path("__debug__/", include("debug_toolbar.urls"))]
