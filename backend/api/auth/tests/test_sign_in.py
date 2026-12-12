from urllib.parse import parse_qs, urlsplit

import pytest


def next_of(url):
    return parse_qs(urlsplit(url).query)["next"][0]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path", ["/o/authorize/?client_id=x&state=y", "/sbornik/program/vytvorit/"]
)
def test_login_required_shows_the_login_form_and_returns(client, path):
    response = client.get(path, follow=True)

    logout_url = response.redirect_chain[-1][0]
    assert urlsplit(logout_url).path == "/logout"
    login_url = next_of(logout_url)
    assert urlsplit(login_url).path == "/login"
    assert next_of(login_url) == path
