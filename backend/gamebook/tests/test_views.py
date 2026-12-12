import pytest


@pytest.mark.parametrize("value", ["abc", "999999"])
def test_rejected_filter_value_is_ignored(client, public_game, value):
    response = client.get("/sbornik/", {"contributor": value})

    assert response.status_code == 200
    assert list(response.context["games"]) == [public_game]


def test_valid_filters_apply_beside_a_rejected_one(client, public_game):
    response = client.get("/sbornik/", {"contributor": "abc", "search_input": "xyzzy"})

    assert list(response.context["games"]) == []
