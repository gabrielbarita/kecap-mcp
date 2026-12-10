"""The one place Kecap decides who can see what.

Rule: if you're not a member of a cookbook, it doesn't exist for you.
Every tool reads recipes and cookbooks through these functions, never
by querying the tables directly.
"""

from sqlalchemy import func, select

from .models import Cookbook, Membership, Recipe, Role

# Higher number = more power. An owner passes any role check.
RANK = {Role.viewer: 1, Role.editor: 2, Role.owner: 3}


class NotFound(Exception):
    """It doesn't exist, OR you're not a member. Same error on purpose."""


class Forbidden(Exception):
    """You're a member, but your role is too low for this action."""


def _visible(user_id):
    """Cookbooks this user belongs to (and their role), skipping deleted ones.

    Every function below joins against this, so the rule lives in one place.
    """
    return (
        select(Cookbook.id, Membership.role)
        .join(Membership, Membership.cookbook_id == Cookbook.id)
        .where(Membership.user_id == user_id, Cookbook.deleted_at.is_(None))
    )


def list_cookbooks(session, user_id):
    """Your cookbooks, your role in each, and how many live recipes each has."""
    vis = _visible(user_id).subquery()
    recipe_count = (
        select(func.count(Recipe.id))
        .where(Recipe.cookbook_id == Cookbook.id, Recipe.deleted_at.is_(None))
        .scalar_subquery()
    )
    rows = session.execute(
        select(Cookbook, vis.c.role, recipe_count)
        .join(vis, vis.c.id == Cookbook.id)
        .order_by(Cookbook.name)
    ).all()
    return [
        {"id": cb.id, "name": cb.name, "role": role, "recipe_count": count}
        for cb, role, count in rows
    ]


def require_role(session, user_id, cookbook_id, min_role):
    """Check the user has at least `min_role` in a cookbook. Returns their role.

    Non-member -> NotFound (Forbidden would confirm the cookbook exists).
    Member with too low a role -> Forbidden.
    """
    vis = _visible(user_id).subquery()
    role = session.execute(
        select(vis.c.role).where(vis.c.id == cookbook_id)
    ).scalar_one_or_none()
    if role is None:
        raise NotFound("cookbook not found")
    if RANK[role] < RANK[min_role]:
        raise Forbidden(f"this needs {min_role.value} access; you are a {role.value}")
    return role


def find_recipes(session, user_id, query=None, cookbook_id=None):
    """Search recipe titles across your cookbooks, or within one of them."""
    vis = _visible(user_id).subquery()
    q = (
        select(Recipe)
        .join(vis, vis.c.id == Recipe.cookbook_id)
        .where(Recipe.deleted_at.is_(None))
    )
    if cookbook_id is not None:
        require_role(session, user_id, cookbook_id, Role.viewer)  # NotFound if not yours
        q = q.where(Recipe.cookbook_id == cookbook_id)
    if query:
        q = q.where(Recipe.title.ilike(f"%{query}%"))
    return list(session.scalars(q.order_by(Recipe.title)))


def get_recipe(session, user_id, recipe_id):
    """One recipe, if it's in a cookbook you belong to and isn't deleted."""
    vis = _visible(user_id).subquery()
    recipe = session.scalars(
        select(Recipe)
        .join(vis, vis.c.id == Recipe.cookbook_id)
        .where(Recipe.id == recipe_id, Recipe.deleted_at.is_(None))
    ).one_or_none()
    if recipe is None:
        raise NotFound("recipe not found")
    return recipe