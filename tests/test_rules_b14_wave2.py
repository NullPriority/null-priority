from __future__ import annotations

import unittest

from quorune.carddb import CardRecord
from quorune.carddb_characteristics import _PRINT_ONLY, choose_rules_name
from quorune.combat_constraints import (
    DeclarationProblem,
    DeclarationRequirement,
    DeclarationRestriction,
)
from quorune.entry_designations import OracleNameChoice, resolve_entry_card_name
from quorune.mana import auto_plan_payment
from quorune.printed_mana_cost_model import phyrexian_mana_choices
from quorune.rules.face_characteristic_values import printed_face_mana_value
from quorune.rules.symbol_mana_value import mana_value_of_cost
from scripts.audit_printing_aliases import collect_aliases


def _record(
    oracle_id: str,
    name: str,
    *,
    layout: str = "normal",
    type_line: str = "Creature",
    faces: tuple[dict, ...] = (),
) -> CardRecord:
    return CardRecord(
        oracle_id=oracle_id,
        name=name,
        layout=layout,
        type_line=type_line,
        mana_cost="{2}",
        mana_value=2.0,
        colors=(),
        color_identity=(),
        power="2" if "Creature" in type_line else None,
        toughness="2" if "Creature" in type_line else None,
        loyalty=None,
        defense=None,
        oracle_text="",
        keywords=(),
        produced_mana=(),
        legalities={"commander": "legal"},
        released_at="2026-01-01",
        faces=faces,
        raw={},
    )


class _MiniDB:
    def __init__(self, records: list[CardRecord]):
        self._records = records

    def lookup(self, submitted: str, *, fuzzy: bool = False, nameable_only: bool = True) -> CardRecord:
        target = submitted.strip().casefold()
        for rec in self._records:
            names = [f["name"].casefold() for f in rec.faces] if rec.faces else [rec.name.casefold()]
            if target in names:
                return rec
        raise KeyError(submitted)


class Wave2B14Tests(unittest.TestCase):
    def test_b14_201_4_and_201_4a_oracle_name_choice_and_characteristic_filter(self) -> None:
        sol_ring = _record("o-1", "Sol Ring", type_line="Artifact")
        island = _record("o-2", "Island", type_line="Basic Land — Island")
        db = _MiniDB([sol_ring, island])

        # Positive: Oracle card name and characteristic-filtered choice
        self.assertEqual("Sol Ring", OracleNameChoice.lookup(db, "Sol Ring").name)
        self.assertEqual("Sol Ring", resolve_entry_card_name(db, "Sol Ring", nonland=True, required_types=("artifact",)))

        # Contrary: token-only / unknown name fails; non-artifact fails artifact filter; land fails nonland filter
        with self.assertRaises(ValueError):
            OracleNameChoice.lookup(db, "Goblin Token")
        with self.assertRaises(ValueError):
            resolve_entry_card_name(db, "Island", nonland=False, required_types=("artifact",))
        with self.assertRaises(ValueError):
            resolve_entry_card_name(db, "Island", nonland=True)

    def test_b14_201_4b_split_half_name_choice_and_half_characteristics(self) -> None:
        fire_ice = _record(
            "split-1",
            "Fire // Ice",
            layout="split",
            type_line="Instant // Instant",
            faces=(
                {"name": "Fire", "type_line": "Instant"},
                {"name": "Ice", "type_line": "Instant"},
            ),
        )
        wear_tear = _record(
            "split-2",
            "Wear // Tear",
            layout="split",
            type_line="Instant // Instant",
            faces=(
                {"name": "Wear", "type_line": "Instant"},
                {"name": "Tear", "type_line": "Instant"},
            ),
        )
        creature_split = _record(
            "split-3",
            "Bears // Bolt",
            layout="split",
            type_line="Creature // Instant",
            faces=(
                {"name": "Bears", "type_line": "Creature — Bear"},
                {"name": "Bolt", "type_line": "Instant"},
            ),
        )
        db = _MiniDB([fire_ice, wear_tear, creature_split])

        # Positive: one half name is choosable and uses only that half's characteristics
        self.assertEqual("Fire", OracleNameChoice.lookup(db, "Fire").name)
        self.assertEqual("Bears", resolve_entry_card_name(db, "Bears", nonland=True, required_types=("creature",)))

        # Contrary: combined split name is rejected, and non-creature half fails creature filter
        self.assertIsNone(choose_rules_name(fire_ice, "Fire // Ice"))
        with self.assertRaises(ValueError):
            OracleNameChoice.lookup(db, "Fire // Ice")
        with self.assertRaises(ValueError):
            resolve_entry_card_name(db, "Bolt", nonland=True, required_types=("creature",))

    def test_b14_201_4f_omen_and_preparation_alternative_names(self) -> None:
        omen = _record(
            "omen-1",
            "Stormbrood // Chilling Gust",
            layout="omen",
            type_line="Creature — Dragon // Sorcery — Omen",
            faces=(
                {"name": "Stormbrood", "type_line": "Creature — Dragon"},
                {"name": "Chilling Gust", "type_line": "Sorcery — Omen"},
            ),
        )
        db = _MiniDB([omen])
        self.assertEqual("Chilling Gust", resolve_entry_card_name(db, "Chilling Gust", nonland=True, required_types=("sorcery",)))
        with self.assertRaises(ValueError):
            resolve_entry_card_name(db, "Chilling Gust", nonland=True, required_types=("creature",))

    def test_b14_201_6_secondary_title_bar_flavor_name_ignored(self) -> None:
        self.assertIn("flavor_name", _PRINT_ONLY)
        card = {"oracle_id": "one", "name": "Zilortha, Strength Incarnate"}
        printing = {**card, "id": "p1", "lang": "en", "flavor_name": "Godzilla, King of the Monsters"}
        with self.assertRaises(ValueError):
            collect_aliases([card], [printing])

        rec = _record("one", "Zilortha, Strength Incarnate", type_line="Legendary Creature — Dinosaur")
        db = _MiniDB([rec])
        self.assertEqual("Zilortha, Strength Incarnate", OracleNameChoice.lookup(db, "Zilortha, Strength Incarnate").name)
        with self.assertRaises(ValueError):
            OracleNameChoice.lookup(db, "Godzilla, King of the Monsters")

    def test_b14_202_1a_and_202_4_mana_payment_and_additional_cost_exclusion(self) -> None:
        # 202.1a: colored, colorless, and generic mana payment
        plan = auto_plan_payment(
            {"W": 1, "C": 1, "GENERIC": 1},
            [],
            starting_pool={"W": 1, "C": 1, "U": 1, "B": 0, "R": 0, "G": 0},
        )
        self.assertEqual({"W": 1, "C": 1, "U": 1, "B": 0, "R": 0, "G": 0}, plan.payment)
        # Contrary: generic/other color cannot pay colored or colorless symbol
        with self.assertRaises(Exception):
            auto_plan_payment(
                {"W": 1, "C": 1, "GENERIC": 1},
                [],
                starting_pool={"W": 0, "C": 0, "U": 3, "B": 0, "R": 0, "G": 0},
            )
        # Phyrexian symbol offers life or mana alternative
        self.assertEqual((("mana", "W"), ("life", 2)), phyrexian_mana_choices("W/P"))

        # 202.4: additional cost in oracle text does not alter mana value
        self.assertEqual(2.0, mana_value_of_cost("{1}{B}"))
        self.assertEqual(2.0, printed_face_mana_value({
            "mana_cost": "{1}{B}",
            "oracle_text": "As an additional cost to cast this spell, sacrifice a creature.",
        }))

    def test_b14_802_3a_multi_defender_attack_restrictions_and_requirements(self) -> None:
        # Whole-group restriction ("only one creature can attack") + per-player requirement ("must attack B")
        problem = DeclarationProblem(
            domains={"a1": ("B", "C"), "a2": ("B", "C")},
            requirements=(
                DeclarationRequirement("must-attack-B", "choose_option", variable="a1", option="B"),
            ),
            restrictions=(
                DeclarationRestriction("at-most-one-attacker", "maximum_total_selections", count=1),
                DeclarationRestriction("at-most-one-at-C", "maximum_option_uses", option="C", count=1),
            ),
        )
        self.assertEqual(1, problem.maximum_satisfied_requirements())
        self.assertTrue(problem.evaluate({"a1": "B"}).legal)
        # Contrary: attacking C violates the requirement when a1->B is legal, and 2 attackers violate whole-group max
        self.assertFalse(problem.evaluate({"a1": "C"}).legal)
        self.assertFalse(problem.evaluate({"a1": "B", "a2": "C"}).legal)


if __name__ == "__main__":
    unittest.main()
