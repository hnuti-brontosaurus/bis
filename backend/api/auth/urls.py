import api.auth.views
from django.urls import path

urlpatterns = [
    path("whoami/", api.auth.views.whoami),
    path("login/", api.auth.views.login),
    path("send_verification_link/", api.auth.views.send_verification_link),
    path("reset_password/", api.auth.views.reset_password),
    path("logout/", api.auth.views.logout),
    path("sign_in/", api.auth.views.sign_in),
]
