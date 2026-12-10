"""Shared test setup.

- Connects to TEST_DATABASE_URL (the Neon `test` branch), never production.
- Rebuilds the tables once per test run.
- Wraps every test in a transaction that is rolled back afterwards,
  so tests never see each other's data.
"""

import os
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from kecap_mcp.models import Base, Cookbook, Membership, Recipe, Role, User

load_dotenv()

NOW = datetime.now(timezone.utc)


@pytest.fixture(scope="session")
def engine():
    test_url = os.environ.get("TEST_DATABASE_URL")
    if not test_url:
        pytest.exit("TEST_DATABASE_URL is not set in .env")
    if test_url == os.environ.get("DATABASE_URL"):
        pytest.exit("TEST_DATABASE_URL is the same as DATABASE_URL. Refusing to wipe production.")

    eng = create_engine(test_url, pool_pre_ping=True)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine):
    conn = engine.connect()
    outer = conn.begin()
    s = Session(bind=conn, join_transaction_mode="create_savepoint")
    yield s
    s.close()
    outer.rollback()  # throw away everything this test wrote
    conn.close()


@pytest.fixture
def world(session):
    """Three users and their cookbooks.

    alice_private   alice owner                      "Alice's sambal", (deleted) "Old soup"
    family          alice owner, bob viewer,         "Rendang", (deleted) "Burnt cake"
                    carol editor
    bob_private     bob owner                        "Bob's secret chili"
    alice_trash     alice owner, cookbook DELETED    "Lost recipe"
    """

    def user(name):
        u = User(email=f"{name}@test.kecap")
        session.add(u)
        return u

    alice, bob, carol = user("alice"), user("bob"), user("carol")
    session.flush()

    def cookbook(name, owner, members=(), deleted=False):
        cb = Cookbook(name=name, owner_id=owner.id, deleted_at=NOW if deleted else None)
        session.add(cb)
        session.flush()
        session.add(Membership(cookbook_id=cb.id, user_id=owner.id, role=Role.owner))
        for member, role in members:
            session.add(Membership(cookbook_id=cb.id, user_id=member.id, role=role))
        return cb

    def recipe(cb, title, by, deleted=False):
        r = Recipe(
            cookbook_id=cb.id,
            title=title,
            servings=4,
            raw_text=f"{title}: the original text",
            created_by=by.id,
            deleted_at=NOW if deleted else None,
        )
        session.add(r)
        return r

    alice_private = cookbook("Alice private", alice)
    family = cookbook("Keluarga", alice, members=[(bob, Role.viewer), (carol, Role.editor)])
    bob_private = cookbook("Bob private", bob)
    alice_trash = cookbook("Alice trash", alice, deleted=True)

    w = SimpleNamespace(
        alice=alice,
        bob=bob,
        carol=carol,
        alice_private=alice_private,
        family=family,
        bob_private=bob_private,
        alice_trash=alice_trash,
        sambal=recipe(alice_private, "Alice's sambal", alice),
        old_soup=recipe(alice_private, "Old soup", alice, deleted=True),
        rendang=recipe(family, "Rendang", alice),
        burnt_cake=recipe(family, "Burnt cake", carol, deleted=True),
        chili=recipe(bob_private, "Bob's secret chili", bob),
        lost=recipe(alice_trash, "Lost recipe", alice),
    )
    session.flush()
    return w
