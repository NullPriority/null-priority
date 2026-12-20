from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_printing import canonical_printing_name, normalized_printing_name
from quorune.carddb import CardDatabase
from quorune.carddb_characteristics import (
    choose_rules_name,
    different_rules_names,
    same_rules_name,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.destruction import (
    DestructionCause,
    DestructionDisposition,
    prepare_destructions,
    request_for_card,
)
from quorune.permanent_transform import (
    PermanentTransformError,
    commit_transform_batch,
    transform_permanent,
)
from quorune.regeneration import create_regeneration_shield
from quorune.replacement.immutable import FrozenMap
from quorune.replacement.ordering import ReplacementChoiceRequired
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.named_controller_draw import FIELD as NAMED_DRAW_FIELD, TEMPLATE as NAMED_DRAW_TEMPLATE, bind as bind_named_draw
from scripts.build_test_database import build_fixture_database


SLICER_FRONT = "Slicer, Hired Muscle"
SLICER_BACK = "Slicer, High-Speed Antagonist"
SLICER_CARD = SLICER_FRONT + " // " + SLICER_BACK


class RulesB14W3KeywordAndNameTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = False

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b14w3_rules.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [
                fixtures / "slicer-hired-muscle-cards.json",
                fixtures / "bound-effect-program-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Rules B14-w3",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_b14w3_701_28f_ordinary_self_conversion_respects_stack_placement_count(self):
        game = self.session(7012803)
        engine = game.engine
        slicer = self.add(engine, SLICER_CARD, zone="battlefield", ref="b14w3-slicer")
        self.assertEqual(0, slicer.transform_count)

        # Ordinary non-day/night conversion without a count snapshot fails closed.
        with self.assertRaises(PermanentTransformError):
            commit_transform_batch(
                engine,
                (slicer,),
                reason="b14w3_missing_snapshot",
                day_night_instruction=False,
                expected_transform_counts={},
                conversion=True,
            )

        # Conversion with matching stack-placement count commits and advances the count.
        first = commit_transform_batch(
            engine,
            (slicer,),
            reason="b14w3_convert_matching",
            day_night_instruction=False,
            expected_transform_counts={slicer.object_id: 0},
            conversion=True,
        )
        self.assertEqual(1, len(first))
        self.assertEqual((SLICER_FRONT, SLICER_BACK, 1), (first[0].previous_face, first[0].current_face, first[0].transform_count))
        self.assertEqual(1, slicer.transform_count)

        # Stale count (0) after intervening conversion is a no-op and does not mutate.
        stale = commit_transform_batch(
            engine,
            (slicer,),
            reason="b14w3_convert_stale",
            day_night_instruction=False,
            expected_transform_counts={slicer.object_id: 0},
            conversion=True,
        )
        self.assertEqual((), stale)
        self.assertEqual((SLICER_BACK, 1), (slicer.active_face, slicer.transform_count))
        self.assertIsNone(
            transform_permanent(
                engine,
                slicer,
                expected_transform_count=0,
                day_night_instruction=False,
            )
        )

        # Matching the updated count (1) converts back cleanly.
        second = commit_transform_batch(
            engine,
            (slicer,),
            reason="b14w3_convert_back",
            day_night_instruction=False,
            expected_transform_counts={slicer.object_id: 1},
            conversion=True,
        )
        self.assertEqual(1, len(second))
        self.assertEqual((SLICER_BACK, SLICER_FRONT, 2), (second[0].previous_face, second[0].current_face, second[0].transform_count))
        self.assertEqual(2, slicer.transform_count)

    def test_b14w3_701_19a_competing_regeneration_and_shield_counter_offers_choice(self):
        game = self.session(7011903)
        engine = game.engine
        bear = self.add(engine, "Generic Bound Body", ref="b14w3-bear")
        create_regeneration_shield(
            engine,
            bear.ref,
            actor="A",
            reason="b14w3_regen_setup",
            logical_object_id=bear.logical_object_id,
        )
        bear.counters["shield"] = 1

        req = request_for_card(bear)
        with self.assertRaises(ReplacementChoiceRequired) as raised:
            prepare_destructions(
                engine,
                (req,),
                cause=DestructionCause.EFFECT,
                actor="A",
                reason="b14w3_competing",
            )

        option_ids = tuple(raised.exception.pending.tree_choice.choice.options)
        self.assertEqual(2, len(option_ids))
        regen_id = next(oid for oid in option_ids if oid.endswith(":regeneration"))
        shield_id = next(oid for oid in option_ids if oid.endswith(":shield"))

        # Affected player can choose regeneration shield first.
        regen_plan = prepare_destructions(
            engine,
            (req,),
            cause=DestructionCause.EFFECT,
            actor="A",
            reason="b14w3_choose_regen",
            replacement_selections=(regen_id,),
        )
        self.assertEqual(DestructionDisposition.REGENERATION, regen_plan.entries[0].disposition)

        # Affected player can instead choose shield counter first.
        shield_plan = prepare_destructions(
            engine,
            (req,),
            cause=DestructionCause.EFFECT,
            actor="A",
            reason="b14w3_choose_shield",
            replacement_selections=(shield_id,),
        )
        self.assertEqual(DestructionDisposition.SHIELD_COUNTER, shield_plan.entries[0].disposition)

    def test_b14w3_201_4g_interchangeable_printing_name_equivalence(self):
        db_path = resolve_pinned_card_db()
        ci_db = CardDatabase(db_path)
        try:
            canonical = "Hansk, Slayer Zealot"
            alias = "Daryl, Hunter of Walkers"
            other = "Spider-Suit"

            canonical_rec = ci_db.lookup(canonical, fuzzy=False)
            alias_rec = ci_db.lookup(alias, fuzzy=False)
            self.assertEqual(canonical_rec.oracle_id, alias_rec.oracle_id)
            self.assertEqual(canonical, canonical_printing_name(alias))
            self.assertEqual(normalized_printing_name(canonical), normalized_printing_name(alias))

            self.assertEqual(canonical, choose_rules_name(canonical_rec, alias))
            self.assertEqual(canonical, choose_rules_name(canonical_rec, canonical))
            self.assertTrue(same_rules_name((canonical,), (alias,)))
            self.assertFalse(different_rules_names((canonical,), (alias,)))
            self.assertTrue(different_rules_names((canonical,), (other,)))
        finally:
            ci_db.close()

    def test_b14w3_201_4g_named_controller_draw_matches_interchangeable_alias(self):
        effect = {"op": "draw_each_player", "count": 1, NAMED_DRAW_FIELD: "Daryl, Hunter of Walkers"}
        program = SimpleNamespace(
            provenance={"template_id": NAMED_DRAW_TEMPLATE},
            effects=(FrozenMap(effect),),
        )
        row_match = SimpleNamespace(object_id="obj-1", ref="ref-1", zone="battlefield", phased_out=False, controller="B")
        row_other = SimpleNamespace(object_id="obj-2", ref="ref-2", zone="battlefield", phased_out=False, controller="C")

        host = SimpleNamespace(
            semantics=SimpleNamespace(get=lambda key: program if key == "k1" else None),
            semantic_program_is_current_trusted=lambda prog: prog is program,
            affected_permanent_object_rows=lambda _controller: (row_match, row_other),
            public_zone_move_rules_names=lambda row: ("Hansk, Slayer Zealot",) if row is row_match else ("Spider-Suit",),
            apnap_order=lambda: ("A", "B", "C", "D"),
        )
        item = SimpleNamespace(
            semantic_key="k1",
            kind="activated_ability",
            controller="A",
            context={"currently_resolving": True},
        )
        bound = bind_named_draw(host, item, effect)
        self.assertEqual({"op": "draw_each_player", "count": 1, "private": True, "players": ["B"]}, bound)


if __name__ == "__main__":
    unittest.main()
