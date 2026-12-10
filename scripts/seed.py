"""Fill the production database with sample cookbooks and recipes.

Run once, from the top-level kecap-mcp folder:
    uv run python scripts/seed.py

Uses DATABASE_URL and KECAP_DEV_USER from .env. Safe to re-run: it stops
if the sample data is already there. To start over, run with --reset
(this deletes ALL rows in every Kecap table).
"""

import os
import sys
from decimal import Decimal

from dotenv import load_dotenv
from sqlalchemy import select, text

load_dotenv()

from kecap_mcp.db import SessionLocal  # noqa: E402  (needs .env loaded first)
from kecap_mcp.models import (
    Base,
    Cookbook,
    Ingredient,
    Membership,
    Recipe,
    Role,
    Step,
    User,
)

ME = os.environ.get("KECAP_DEV_USER")
FRIEND = os.environ.get("KECAP_SECOND_USER", "friend@example.com")

# (title, servings, raw_text, [(name, qty, unit, grams, raw_span, flag)], [steps])
RECIPES = {
    "My recipes": [
        (
            "Sambal matah",
            4,
            "10 shallots, 5 red chilies, 3 stalks lemongrass, 4 lime leaves, "
            "3 tbsp coconut oil, salt to taste. Slice everything thin, pour hot oil over.",
            [
                ("shallot", 10, None, 250, "10 shallots", None),
                ("red chili", 5, None, 50, "5 red chilies", None),
                ("lemongrass", 3, "stalk", 60, "3 stalks lemongrass", None),
                ("kaffir lime leaf", 4, None, 2, "4 lime leaves", None),
                ("coconut oil", 3, "tbsp", 42, "3 tbsp coconut oil", None),
                ("salt", None, None, None, "salt to taste", "vague_amount"),
            ],
            [
                "Slice the shallots, chilies and lemongrass very thin.",
                "Shred the lime leaves and mix everything with salt.",
                "Heat the coconut oil until shimmering and pour it over.",
            ],
        ),
        (
            "Nasi goreng",
            2,
            "2 cups cooked rice (day old), 2 eggs, 2 cloves garlic, 3 shallots, "
            "2 tbsp kecap manis, 1 tsp terasi, oil for frying.",
            [
                ("cooked rice", 2, "cup", 360, "2 cups cooked rice", None),
                ("egg", 2, None, 100, "2 eggs", None),
                ("garlic", 2, "clove", 6, "2 cloves garlic", None),
                ("shallot", 3, None, 75, "3 shallots", None),
                ("kecap manis", 2, "tbsp", 40, "2 tbsp kecap manis", None),
                ("terasi", 1, "tsp", 5, "1 tsp terasi", None),
                ("oil", None, None, None, "oil for frying", "vague_amount"),
            ],
            [
                "Pound the garlic, shallots and terasi into a paste.",
                "Fry the paste in oil until fragrant, then add the rice.",
                "Stir in the kecap manis and fry until the rice is coated.",
                "Top with fried eggs.",
            ],
        ),
    ],
    "Keluarga": [
        (
            "Rendang daging",
            6,
            "1 kg beef chuck, 800 ml coconut milk, 2 stalks lemongrass, "
            "5 lime leaves, 1 turmeric leaf, spice paste: 15 shallots, 6 garlic, "
            "10 red chilies, 3 cm galangal, 3 cm ginger. Cook low for 3-4 hours.",
            [
                ("beef chuck", 1, "kg", 1000, "1 kg beef chuck", None),
                ("coconut milk", 800, "ml", 820, "800 ml coconut milk", None),
                ("lemongrass", 2, "stalk", 40, "2 stalks lemongrass", None),
                ("kaffir lime leaf", 5, None, 2.5, "5 lime leaves", None),
                ("turmeric leaf", 1, None, 2, "1 turmeric leaf", None),
                ("shallot", 15, None, 375, "15 shallots", None),
                ("garlic", 6, "clove", 18, "6 garlic", None),
                ("red chili", 10, None, 100, "10 red chilies", None),
                ("galangal", 3, "cm", 15, "3 cm galangal", None),
                ("ginger", 3, "cm", 15, "3 cm ginger", None),
            ],
            [
                "Blend the shallots, garlic, chilies, galangal and ginger into a paste.",
                "Simmer the paste with the coconut milk and the leaves.",
                "Add the beef and cook on low, stirring often, for 3 to 4 hours until dry and dark.",
            ],
        ),
        (
            "Soto ayam",
            4,
            "1 whole chicken, 2 liters water, 3 cm turmeric, a little ginger, "
            "2 stalks lemongrass, rice noodles, bean sprouts, boiled eggs.",
            [
                ("whole chicken", 1, None, 1500, "1 whole chicken", None),
                ("water", 2, "l", 2000, "2 liters water", None),
                ("turmeric", 3, "cm", 15, "3 cm turmeric", None),
                ("ginger", None, None, None, "a little ginger", "vague_amount"),
                ("lemongrass", 2, "stalk", 40, "2 stalks lemongrass", None),
                ("rice noodles", None, None, None, "rice noodles", "missing_amount"),
                ("bean sprouts", None, None, None, "bean sprouts", "missing_amount"),
                ("boiled egg", None, None, None, "boiled eggs", "missing_amount"),
            ],
            [
                "Simmer the chicken in the water with turmeric, ginger and lemongrass for 1 hour.",
                "Shred the chicken and strain the broth.",
                "Serve over noodles and bean sprouts with the eggs.",
            ],
        ),
    ],
    "Friend's private": [
        (
            "Chili crisp noodles",
            1,
            "100 g wheat noodles, 1 tbsp chili crisp, 1 tsp soy sauce, 1 scallion.",
            [
                ("wheat noodles", 100, "g", 100, "100 g wheat noodles", None),
                ("chili crisp", 1, "tbsp", 15, "1 tbsp chili crisp", None),
                ("soy sauce", 1, "tsp", 5, "1 tsp soy sauce", None),
                ("scallion", 1, None, 15, "1 scallion", None),
            ],
            ["Boil the noodles.", "Toss with chili crisp and soy sauce; top with scallion."],
        ),
    ],
}


def main():
    if not ME:
        sys.exit("Set KECAP_DEV_USER=your@email in .env first.")

    with SessionLocal() as s:
        if "--reset" in sys.argv:
            tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
            s.execute(text(f"TRUNCATE {tables} CASCADE"))
            s.commit()
            print("Deleted all rows.")

        if s.scalar(select(User).where(User.email == ME)):
            sys.exit(f"{ME} already exists; sample data looks seeded. Use --reset to start over.")

        me, friend = User(email=ME), User(email=FRIEND)
        s.add_all([me, friend])
        s.flush()

        def cookbook(name, owner, members=()):
            cb = Cookbook(name=name, owner_id=owner.id)
            s.add(cb)
            s.flush()
            s.add(Membership(cookbook_id=cb.id, user_id=owner.id, role=Role.owner))
            for user, role in members:
                s.add(Membership(cookbook_id=cb.id, user_id=user.id, role=role))
            return cb

        books = {
            "My recipes": (cookbook("My recipes", me), me),
            "Keluarga": (cookbook("Keluarga", me, [(friend, Role.viewer)]), me),
            "Friend's private": (cookbook("Friend's private", friend), friend),
        }

        for book_name, recipes in RECIPES.items():
            cb, author = books[book_name]
            for title, servings, raw, ingredients, steps in recipes:
                r = Recipe(
                    cookbook_id=cb.id,
                    title=title,
                    servings=servings,
                    raw_text=raw,
                    created_by=author.id,
                )
                r.ingredients = [
                    Ingredient(
                        position=i,
                        name=name,
                        qty=None if qty is None else Decimal(str(qty)),
                        unit=unit,
                        grams=None if grams is None else Decimal(str(grams)),
                        raw_span=span,
                        flag=flag,
                    )
                    for i, (name, qty, unit, grams, span, flag) in enumerate(ingredients, 1)
                ]
                r.steps = [Step(n=i, text=t) for i, t in enumerate(steps, 1)]
                s.add(r)

        s.commit()
        print(f"Seeded: {ME} (owner of 'My recipes' and 'Keluarga')")
        print(f"        {FRIEND} (viewer of 'Keluarga', owner of \"Friend's private\")")


if __name__ == "__main__":
    main()
