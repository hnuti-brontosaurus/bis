from bis.models import User
from common.policies import policy
from django.contrib.auth.models import AnonymousUser
from nest_boxes.models import Area


def areas_policy(user):
    return policy(user, Area, "frontend")


def is_manager(user):
    return areas_policy(user).has_add_permission()


def can_manage(user, area):
    return areas_policy(user).has_change_permission(area)


def manageable_areas(user):
    return areas_policy(user).filter_visible()


def fresh(user):
    return User.objects.get(pk=user.pk)


def test_nest_box_cleaner_manages_every_area(movement, area, other_area, manager):
    movement.nest_box_managers.add(manager)
    manager = fresh(manager)
    assert is_manager(manager)
    assert set(manageable_areas(manager)) == {area, other_area}


def test_board_manages_the_units_areas(movement, unit, area, other_area, manager):
    unit.board_members.add(manager)
    manager = fresh(manager)
    assert is_manager(manager)
    assert can_manage(manager, area)
    assert not can_manage(manager, other_area)


def test_board_manages_before_the_first_area(movement, unit, manager):
    unit.board_members.add(manager)
    assert is_manager(fresh(manager))
    assert not manageable_areas(fresh(manager)).exists()


def test_units_nest_box_cleaner_manages_before_the_first_area(movement, unit, manager):
    unit.nest_box_managers.add(manager)
    assert is_manager(fresh(manager))
    assert not manageable_areas(fresh(manager)).exists()


def test_units_nest_box_cleaner_manages_the_units_areas(
    movement, unit, area, other_area, manager
):
    unit.nest_box_managers.add(manager)
    assert list(manageable_areas(fresh(manager))) == [area]


def test_others_do_not_manage(movement, area, manager):
    assert not is_manager(manager)
    assert not can_manage(manager, area)
    assert not is_manager(AnonymousUser())
    assert not manageable_areas(AnonymousUser()).exists()


def test_superuser_manages(movement, area):
    assert is_manager(fresh(movement.director))
    assert can_manage(fresh(movement.director), area)


def test_bot_manages_by_its_roles_only_over_the_mcp(movement, area, manager):
    manager.is_bot = True
    manager.save()
    movement.nest_box_managers.add(manager)
    bot = fresh(manager)
    assert not is_manager(bot)
    assert not manageable_areas(bot).exists()
    assert policy(bot, Area, "mcp").has_change_permission(area)
    assert policy(bot, Area, "mcp").filter_visible().count() == 1


def test_bot_without_a_role_manages_nothing(movement, area, manager):
    manager.is_bot = True
    manager.save()
    bot = fresh(manager)
    assert not policy(bot, Area, "mcp").has_change_permission(area)
    assert not policy(bot, Area, "mcp").filter_visible().exists()
