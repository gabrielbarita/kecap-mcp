"""Permission tests for access.py. Written BEFORE access.py exists.

The contract these tests define for src/kecap_mcp/access.py:

    class NotFound(Exception)    # doesn't exist, OR you're not a member (same error on purpose)
    class Forbidden(Exception)   # you're a member, but your role is too low

    list_cookbooks(session, user_id) -> list[dict]
        [{"id", "name", "role", "recipe_count"}], only your non-deleted cookbooks

    find_recipes(session, user_id, query=None, cookbook_id=None) -> list[Recipe]
        title search across your cookbooks; a cookbook_id you can't see raises NotFound

    get_recipe(session, user_id, recipe_id) -> Recipe

    require_role(session, user_id, cookbook_id, min_role) -> Role
        owner > editor > viewer; non-member raises NotFound, too-low role raises Forbidden

Rule behind every test: if you're not a member, the cookbook doesn't exist for you.
"""

import uuid

import pytest

from kecap_mcp import access
from kecap_mcp.models import Role


def titles(recipes):
    return {r.title for r in recipes}


# --- Listing cookbooks ---------------------------------------------------------


def test_each_user_lists_only_their_own_cookbooks(session, world):
    def listed(user):
        return {(c["name"], c["role"]) for c in access.list_cookbooks(session, user.id)}

    assert listed(world.alice) == {("Alice private", Role.owner), ("Keluarga", Role.owner)}
    assert listed(world.bob) == {("Keluarga", Role.viewer), ("Bob private", Role.owner)}
    assert listed(world.carol) == {("Keluarga", Role.editor)}


def test_recipe_count_skips_deleted_recipes(session, world):
    counts = {c["name"]: c["recipe_count"] for c in access.list_cookbooks(session, world.alice.id)}
    assert counts == {"Alice private": 1, "Keluarga": 1}


# --- Reading someone else's private recipes ------------------------------------


def test_cannot_get_recipe_from_someone_elses_private_cookbook(session, world):
    with pytest.raises(access.NotFound):
        access.get_recipe(session, world.alice.id, world.chili.id)
    with pytest.raises(access.NotFound):
        access.get_recipe(session, world.bob.id, world.sambal.id)


def test_search_never_returns_someone_elses_recipes(session, world):
    assert titles(access.find_recipes(session, world.alice.id)) == {"Alice's sambal", "Rendang"}
    assert access.find_recipes(session, world.alice.id, query="chili") == []


def test_search_in_someone_elses_cookbook_is_not_found(session, world):
    with pytest.raises(access.NotFound):
        access.find_recipes(session, world.alice.id, cookbook_id=world.bob_private.id)


def test_someone_elses_recipe_looks_exactly_like_a_missing_one(session, world):
    """Same error for 'exists but not yours' and 'doesn't exist', so IDs can't be probed."""
    with pytest.raises(access.NotFound) as theirs:
        access.get_recipe(session, world.alice.id, world.chili.id)
    with pytest.raises(access.NotFound) as missing:
        access.get_recipe(session, world.alice.id, uuid.uuid4())
    assert str(theirs.value) == str(missing.value)


# --- Shared cookbooks and roles ------------------------------------------------


def test_viewer_can_read_shared_cookbook(session, world):
    assert access.get_recipe(session, world.bob.id, world.rendang.id).id == world.rendang.id
    found = access.find_recipes(session, world.bob.id, cookbook_id=world.family.id)
    assert titles(found) == {"Rendang"}


def test_viewer_cannot_edit(session, world):
    with pytest.raises(access.Forbidden):
        access.require_role(session, world.bob.id, world.family.id, Role.editor)


def test_editor_can_edit_but_not_manage(session, world):
    assert access.require_role(session, world.carol.id, world.family.id, Role.editor) == Role.editor
    with pytest.raises(access.Forbidden):
        access.require_role(session, world.carol.id, world.family.id, Role.owner)


def test_owner_has_every_role(session, world):
    for role in (Role.viewer, Role.editor, Role.owner):
        assert access.require_role(session, world.alice.id, world.family.id, role) == Role.owner


def test_non_member_gets_not_found_not_forbidden(session, world):
    """Forbidden would confirm the cookbook exists. Non-members get NotFound."""
    with pytest.raises(access.NotFound):
        access.require_role(session, world.carol.id, world.alice_private.id, Role.viewer)


# --- Soft deletes --------------------------------------------------------------


def test_deleted_recipe_is_hidden(session, world):
    with pytest.raises(access.NotFound):
        access.get_recipe(session, world.alice.id, world.old_soup.id)
    assert "Burnt cake" not in titles(access.find_recipes(session, world.carol.id))


def test_deleted_cookbook_and_its_recipes_are_hidden(session, world):
    names = {c["name"] for c in access.list_cookbooks(session, world.alice.id)}
    assert "Alice trash" not in names
    with pytest.raises(access.NotFound):
        access.get_recipe(session, world.alice.id, world.lost.id)
    with pytest.raises(access.NotFound):
        access.require_role(session, world.alice.id, world.alice_trash.id, Role.viewer)
