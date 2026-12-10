"""Kecap database tables (SQLAlchemy 2.0).

Every table matches the architecture doc. Access is decided only by
`memberships`; nothing else grants a user access to a cookbook.
"""

import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Role(str, enum.Enum):
    owner = "owner"
    editor = "editor"
    viewer = "viewer"


def _id() -> Mapped[uuid.UUID]:
    # UUIDs instead of 1, 2, 3 so IDs can't be guessed.
    return mapped_column(primary_key=True, default=uuid.uuid4)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


# --- People and access ---------------------------------------------------------


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = _id()
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    created_at: Mapped[datetime] = _created()

    memberships: Mapped[list["Membership"]] = relationship(back_populates="user")


class Cookbook(Base):
    __tablename__ = "cookbooks"

    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(200))
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    memberships: Mapped[list["Membership"]] = relationship(back_populates="cookbook")
    recipes: Mapped[list["Recipe"]] = relationship(back_populates="cookbook")


class Membership(Base):
    """The only source of access. No row here = no access."""

    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("cookbook_id", "user_id"),)

    id: Mapped[uuid.UUID] = _id()
    cookbook_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cookbooks.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[Role] = mapped_column(Enum(Role, name="role"))
    created_at: Mapped[datetime] = _created()

    cookbook: Mapped[Cookbook] = relationship(back_populates="memberships")
    user: Mapped[User] = relationship(back_populates="memberships")


class Invite(Base):
    __tablename__ = "invites"

    id: Mapped[uuid.UUID] = _id()
    cookbook_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cookbooks.id"), index=True)
    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[Role] = mapped_column(Enum(Role, name="role"))
    token: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- Recipes -------------------------------------------------------------------


class Recipe(Base):
    __tablename__ = "recipes"

    id: Mapped[uuid.UUID] = _id()
    cookbook_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cookbooks.id"), index=True)
    title: Mapped[str] = mapped_column(String(200), index=True)
    servings: Mapped[int | None] = mapped_column(Integer)
    raw_text: Mapped[str] = mapped_column(Text)  # the original words, kept as-is
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    cookbook: Mapped[Cookbook] = relationship(back_populates="recipes")
    ingredients: Mapped[list["Ingredient"]] = relationship(
        back_populates="recipe", order_by="Ingredient.position", cascade="all, delete-orphan"
    )
    steps: Mapped[list["Step"]] = relationship(
        back_populates="recipe", order_by="Step.n", cascade="all, delete-orphan"
    )


class Ingredient(Base):
    __tablename__ = "ingredients"

    id: Mapped[uuid.UUID] = _id()
    recipe_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recipes.id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(200))
    qty: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))  # None when vague
    unit: Mapped[str | None] = mapped_column(String(32))
    grams: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    raw_span: Mapped[str] = mapped_column(Text)  # exact words this came from
    flag: Mapped[str | None] = mapped_column(String(64))  # e.g. "vague_amount"

    recipe: Mapped[Recipe] = relationship(back_populates="ingredients")


class Step(Base):
    __tablename__ = "steps"

    id: Mapped[uuid.UUID] = _id()
    recipe_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recipes.id"), index=True)
    n: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)

    recipe: Mapped[Recipe] = relationship(back_populates="steps")


class Version(Base):
    """One row per edit, so any change can be undone."""

    __tablename__ = "versions"

    id: Mapped[uuid.UUID] = _id()
    recipe_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recipes.id"), index=True)
    editor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    snapshot: Mapped[dict] = mapped_column(JSONB)  # full recipe before the edit
    ts: Mapped[datetime] = _created()


# --- Support -------------------------------------------------------------------


class NutritionCache(Base):
    __tablename__ = "nutrition_cache"

    ingredient_key: Mapped[str] = mapped_column(String(200), primary_key=True)
    fdc_id: Mapped[int | None] = mapped_column(Integer)
    per_100g: Mapped[dict] = mapped_column(JSONB)
    fetched_at: Mapped[datetime] = _created()


class Audit(Base):
    """Append-only. Never update or delete rows here."""

    __tablename__ = "audit"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = _created()
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    tool: Mapped[str] = mapped_column(String(64))
    args_hash: Mapped[str] = mapped_column(String(64))
    result_ids: Mapped[list | None] = mapped_column(JSONB)
    latency_ms: Mapped[int] = mapped_column(Integer)
