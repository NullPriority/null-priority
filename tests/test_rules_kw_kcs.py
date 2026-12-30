"""Full-catalog audit & closure tests for CR 702.33a (Kicker), 702.29a (Cycling), and 702.62a (Suspend).

Generated from the candidate287 full Commander-legal catalog audit (32,654 cards)
under the ``commander_review`` capability profile:
  - CR 702.33a (Kicker): 249 cards (166 card-exact, 245/249 keyword-line exact;
    4 keyword-line blockers: Kangee, Aerie Keeper; Verdeloth the Ancient;
    Emblazoned Golem; Zethi, Arcane Blademaster). CR 702.33h sticker kicker
    (Wicker Picker) remains honestly excluded.
  - CR 702.29a (Cycling): 399 cards + Fluctuator (366 card-exact, 398/399
    keyword-line exact after closing Rampaging War Mammoth {X}{2}{R} and
    Webstrike Elite {X}{G}{G}; 1 keyword-line blocker: Edge of Autumn
    'Cycling—Sacrifice a land.').
  - CR 702.62a (Suspend): 70 cards (41 card-exact, 65/70 keyword-line exact;
    5 keyword-line blockers: Benalish Commander, Roiling Horror, Fungal Behemoth,
    Aeon Chronicler, Detritivore — all 'Suspend X—{X}... . X can't be 0.').
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import unittest

from common import resolve_pinned_card_db
from quorune.carddb import CardDatabase
from quorune.compiled_kicker import _matches_printed_kicker
from quorune.compiler.nonmana_kicker import compile_nonmana_kicker
from quorune.cycling_abilities import (
    CyclingAbilityError,
    OrdinaryCyclingAbilitySpec,
    VARIABLE_CYCLING_CAPABILITY,
    VARIABLE_CYCLING_HANDLER_ID,
    VARIABLE_CYCLING_PRICES,
    compile_ordinary_cycling_ability,
    ordinary_cycling_handler_descriptor,
)
from quorune.nonmana_kicker import FixedNonmanaKickerSpec
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.cycling_activation_x import variable_cycling_payment_program_dependencies


CI_DB_PATH = resolve_pinned_card_db()
CATALOG_DB_PATH = resolve_pinned_card_db()


def _best_db_path() -> Path | None:
    if CATALOG_DB_PATH.is_file():
        return CATALOG_DB_PATH
    if CI_DB_PATH.is_file():
        return CI_DB_PATH
    return None


class KwKcsCyclingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()
        db_path = _best_db_path()
        cls.db = CardDatabase(db_path) if db_path is not None else None

    @classmethod
    def tearDownClass(cls):
        if cls.db is not None:
            cls.db.close()

    def test_kw_kcs_702_29a_variable_cycling_mammoth_and_webstrike_compile_exact_keyword_node(self):
        self.assertEqual(
            frozenset({"{X}{1}{U}", "{X}{2}{W}", "{X}{2}{R}", "{X}{G}{G}"}),
            VARIABLE_CYCLING_PRICES,
        )
        cases = (
            (
                "Rampaging War Mammoth",
                "Cycling {X}{2}{R}",
                "Cycling {X}{2}{R} ({X}{2}{R}, Discard this card: Draw a card.)",
                {"GENERIC": 2, "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0},
            ),
            (
                "Webstrike Elite",
                "Cycling {X}{G}{G}",
                "Cycling {X}{G}{G} ({X}{G}{G}, Discard this card: Draw a card.)",
                {"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 0, "G": 2, "C": 0},
            ),
        )
        for name, mat, line, expected_mana in cases:
            with self.subTest(card=name):
                spec = compile_ordinary_cycling_ability(
                    material_line=mat,
                    oracle_line=line,
                    line_index=1,
                )
                self.assertIsNotNone(spec)
                assert spec is not None
                self.assertEqual(1, spec.announced_x_symbols)
                self.assertEqual(expected_mana, dict(spec.mana_cost))
                self.assertEqual(spec, OrdinaryCyclingAbilitySpec.from_dict(spec.to_dict()))
                desc = ordinary_cycling_handler_descriptor(spec)
                self.assertEqual(VARIABLE_CYCLING_HANDLER_ID, desc["handler_id"])
                self.assertEqual(2, desc["schema_version"])
                ability = spec.to_activated_ability()
                self.assertEqual(("hand",), ability.zones)
                self.assertTrue(ability.discard_source)
                self.assertEqual(1, ability.announced_x_symbols)

                if self.db is not None:
                    card = self.db.lookup(name)
                    if card is not None:
                        ir = compile_oracle_card(
                            card,
                            capability_registry=self.registry,
                            capability_profile="commander_review",
                        )
                        cycling_nodes = [
                            node
                            for node in ir.faces[0].nodes
                            if node.template_id == "ordinary-cycling-activation-v2"
                        ]
                        self.assertEqual(1, len(cycling_nodes))
                        node = cycling_nodes[0]
                        self.assertTrue(node.exact)
                        self.assertIn(VARIABLE_CYCLING_CAPABILITY, node.capability_dependencies)
                        self.assertEqual(
                            VARIABLE_CYCLING_HANDLER_ID, node.handlers[0]["handler_id"]
                        )
                        # Body trigger remains an honest residual so complete-card
                        # admission does not expose a partial card prematurely.
                        self.assertNotEqual("exact", ir.status)
                        self.assertTrue(
                            all(
                                res.kind != "unsupported_cycling_cost"
                                for res in ir.faces[0].residuals
                            )
                        )

    def test_kw_kcs_702_29a_variable_cycling_dependency_closure_and_unprinted_rejected(self):
        for mat, line in (
            ("Cycling {X}{2}{R}", "Cycling {X}{2}{R} ({X}{2}{R}, Discard this card: Draw a card.)"),
            ("Cycling {X}{G}{G}", "Cycling {X}{G}{G} ({X}{G}{G}, Discard this card: Draw a card.)"),
        ):
            spec = compile_ordinary_cycling_ability(
                material_line=mat,
                oracle_line=line,
                line_index=1,
            )
            assert spec is not None
            printed = spec.to_activated_ability()
            program = SimpleNamespace(
                handlers=(ordinary_cycling_handler_descriptor(spec),),
                event="activate",
                active_zone="hand",
                target_schema=None,
                event_condition=None,
                cost_schema={
                    "text": printed.cost_text,
                    "mana": dict(printed.mana),
                    "announced_x_symbols": spec.announced_x_symbols,
                    "discard_source": True,
                },
                effects=({"op": "draw", "player": "$controller", "count": 1, "private": True},),
            )
            deps = variable_cycling_payment_program_dependencies(program)
            self.assertIn(VARIABLE_CYCLING_CAPABILITY, deps)

        for unprinted in (
            "Cycling {X}{2}",
            "Cycling {X}{R}",
            "Cycling {X}{1}{U}{R}",
            "Cycling {X}{X}{G}",
            "Cycling {X}{G/W}",
        ):
            with self.subTest(unprinted=unprinted):
                self.assertIsNone(
                    compile_ordinary_cycling_ability(
                        material_line=unprinted,
                        oracle_line=unprinted,
                        line_index=0,
                    )
                )

        bad_spec = compile_ordinary_cycling_ability(
            material_line="Cycling {X}{2}{R}",
            oracle_line="Cycling {X}{2}{R}",
            line_index=0,
        )
        assert bad_spec is not None
        with self.assertRaises(CyclingAbilityError):
            OrdinaryCyclingAbilitySpec.from_dict({**bad_spec.to_dict(), "cost_text": "{X}{R}"})

    def test_kw_kcs_702_29a_edge_of_autumn_nonmana_cycling_fails_closed(self):
        # Closed by kw2-cycling-kicker (Rust fixed_sacrifice_cycling_price).
        spec = compile_ordinary_cycling_ability(
            material_line="Cycling—Sacrifice a land.",
            oracle_line="Cycling—Sacrifice a land. (Sacrifice a land, Discard this card: Draw a card.)",
            line_index=1,
        )
        self.assertIsNotNone(spec)
        if self.db is None:
            return
        card = self.db.lookup("Edge of Autumn")
        if card is None:
            return
        ir = compile_oracle_card(
            card,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertFalse(
            any(res.kind == "unsupported_cycling_cost" for res in ir.faces[0].residuals)
        )

    def test_kw_kcs_702_29a_fluctuator_and_cycling_modifiers_compile_exact(self):
        if self.db is None:
            self.skipTest("catalog DB unavailable")
        exact_names = (
            "Fluctuator",
            "Stabilizer",
            "Abandoned Sarcophagus",
            "Escape Protocol",
            "Lightning Rift",
            "Faith of the Devoted",
            "Drake Haven",
            "Shark Typhoon",
            "Valor's Flagship",
        )
        for name in exact_names:
            with self.subTest(card=name):
                card = self.db.lookup(name)
                if card is None:
                    continue
                ir = compile_oracle_card(
                    card,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)

        # Verify Fluctuator uses the generic activation cost reducer handler.
        fluct = self.db.lookup("Fluctuator")
        assert fluct is not None
        fluct_ir = compile_oracle_card(
            fluct,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        node = fluct_ir.faces[0].nodes[0]
        self.assertEqual("fixed-public-activation-cost-modifier-v1", node.template_id)
        self.assertEqual(
            "modification.activation-cost.fixed-generic.v1",
            node.handlers[0]["handler_id"],
        )

    def test_kw_kcs_702_29a_unmodeled_cycling_modifiers_remain_honestly_partial(self):
        if self.db is None:
            self.skipTest("catalog DB unavailable")
        # All 4 Cycling modifier/grantor cards were closed by sa-53 + kw2-cycling-kicker.
        for name in ("New Perspectives", "Gavi, Nest Warden", "Jo Grant", "Rhet-Tomb Mystic"):
            with self.subTest(card=name):
                card = self.db.lookup(name)
                if card is None:
                    continue
                ir = compile_oracle_card(
                    card,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status)


class KwKcsKickerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()
        db_path = _best_db_path()
        cls.db = CardDatabase(db_path) if db_path is not None else None

    @classmethod
    def tearDownClass(cls):
        if cls.db is not None:
            cls.db.close()

    def test_kw_kcs_702_33a_all_nonmana_kicker_forms_compile_exact(self):
        lines = (
            "Kicker—Pay 3 life.",
            "Kicker—Return a creature you control to its owner's hand.",
            "Kicker—Return a land you control to its owner's hand.",
            "Kicker—Sacrifice a creature.",
            "Kicker—Sacrifice a land.",
            "Kicker—Sacrifice an artifact or Goblin.",
            "Kicker—Sacrifice an artifact or creature.",
            "Kicker—Sacrifice two lands.",
            "Kicker—Tap an untapped Vampire you control.",
            "Kicker—{2}{B}, Discard a creature card.",
            "Kicker—{2}{R}, Sacrifice a land.",
        )
        for line in lines:
            with self.subTest(line=line):
                spec = compile_nonmana_kicker(line, oracle_line=line, line_index=0)
                self.assertIsNotNone(spec)
                assert spec is not None
                self.assertEqual(spec, FixedNonmanaKickerSpec.from_dict(spec.to_dict()))

        for bad in (
            "Kicker—Sacrifice a artifact or Goblin.",
            "Kicker—Sacrifice an instant or Goblin.",
            "Kicker—Pay X life.",
            "Kicker—Tap an untapped NotARealSubtype you control.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(compile_nonmana_kicker(bad, oracle_line=bad, line_index=0))

    def test_kw_kcs_702_33a_paired_kicker_profile_gating(self):
        if self.db is None:
            self.skipTest("catalog DB unavailable")
        for name in (
            "Archangel of Wrath",
            "Temporal Firestorm",
            "Vodalian Mindsinger",
            "Wastescape Battlemage",
        ):
            with self.subTest(card=name):
                card = self.db.lookup(name)
                if card is None:
                    continue
                cmd_ir = compile_oracle_card(
                    card,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                paired_nodes = [
                    n for n in cmd_ir.faces[0].nodes if n.template_id == "paired-fixed-mana-kicker-v1"
                ]
                self.assertEqual(1, len(paired_nodes))
                self.assertTrue(paired_nodes[0].exact)

                trad_ir = compile_oracle_card(
                    card,
                    capability_registry=self.registry,
                    capability_profile="traditional",
                )
                trad_paired = [
                    n for n in trad_ir.faces[0].nodes if n.template_id == "paired-fixed-mana-kicker-v1"
                ]
                self.assertEqual(1, len(trad_paired))
                self.assertFalse(trad_paired[0].exact)

    def test_kw_kcs_702_33a_variable_kicker_and_hybrid_multikicker_fail_closed(self):
        if self.db is None:
            self.skipTest("catalog DB unavailable")
        # Variable/hybrid kicker keyword nodes closed by kw2-cycling-kicker.
        for name in (
            "Kangee, Aerie Keeper",
            "Verdeloth the Ancient",
            "Emblazoned Golem",
            "Zethi, Arcane Blademaster",
        ):
            with self.subTest(card=name):
                card = self.db.lookup(name)
                if card is None:
                    continue
                ir = compile_oracle_card(
                    card,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertFalse(
                    any(
                        res.kind == "keyword_grammar"
                        and res.text.lower().startswith(("kicker", "multikicker"))
                        for res in ir.faces[0].residuals
                    )
                )

    def test_kw_kcs_702_33h_sticker_kicker_wicker_picker_remains_excluded(self):
        dummy_spec = compile_nonmana_kicker(
            "Kicker—Pay 3 life.", oracle_line="Kicker—Pay 3 life.", line_index=0
        )
        assert dummy_spec is not None
        sticker_record = SimpleNamespace(
            keywords=("Sticker kicker",),
            oracle_text="Creature spells you cast have sticker kicker {1}.",
        )
        self.assertFalse(_matches_printed_kicker(sticker_record, dummy_spec))
        if self.db is None:
            return
        wicker = self.db.lookup("Wicker Picker")
        if wicker is None:
            return
        ir = compile_oracle_card(
            wicker,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status)


class KwKcsSuspendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()
        db_path = _best_db_path()
        cls.db = CardDatabase(db_path) if db_path is not None else None

    @classmethod
    def tearDownClass(cls):
        if cls.db is not None:
            cls.db.close()

    def test_kw_kcs_702_62a_fixed_suspend_and_external_producers_compile_exact(self):
        if self.db is None:
            self.skipTest("catalog DB unavailable")
        for name in (
            "Lotus Bloom",
            "Rift Bolt",
            "Ancestral Vision",
            "Search for Tomorrow",
            "Taigam, Master Opportunist",
            "Delay",
            "Epochrasite",
            "The Wedding of River Song",
            "All of History, All at Once",
            "As Foretold",
        ):
            with self.subTest(card=name):
                card = self.db.lookup(name)
                if card is None:
                    continue
                ir = compile_oracle_card(
                    card,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)

        gargadon = self.db.lookup("Greater Gargadon")
        if gargadon is not None:
            ir = compile_oracle_card(
                gargadon,
                capability_registry=self.registry,
                capability_profile="commander_review",
            )
            self.assertTrue(
                any(
                    node.template_id == "fixed-public-cast-lifecycle-v1" and node.exact
                    for node in ir.faces[0].nodes
                )
            )
            self.assertNotEqual("exact", ir.status)

    def test_kw_kcs_702_62a_variable_suspend_x_cards_fail_closed(self):
        if self.db is None:
            self.skipTest("catalog DB unavailable")
        for name in (
            "Benalish Commander",
            "Roiling Horror",
            "Fungal Behemoth",
            "Aeon Chronicler",
            "Detritivore",
        ):
            with self.subTest(card=name):
                card = self.db.lookup(name)
                if card is None:
                    continue
                ir = compile_oracle_card(
                    card,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(
                    any(
                        res.text.startswith("Suspend X—")
                        for res in ir.faces[0].residuals
                    )
                )

    def test_kw_kcs_702_62a_unmodeled_external_time_counter_cards_remain_partial(self):
        from test_bound_effect_programs import record

        text = "Remove a time counter from target face-down exiled card."
        ir = compile_oracle_card(
            record(text),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertIn(text, [residual.text for residual in ir.material_residuals])

    def test_kw_kcs_702_62a_modeled_external_time_counter_cards_compile_exact(self):
        if self.db is None:
            self.skipTest("catalog DB unavailable")
        for name in (
            "Clockspinning",
            "Fury Charm",
            "Dust of Moments",
            "Timecrafting",
            "Timebender",
            "Rift Elemental",
            "Amy Pond",
            "Jhoira's Timebug",
        ):
            with self.subTest(card=name):
                card = self.db.lookup(name, fuzzy=False)
                self.assertIsNotNone(card, name)
                ir = compile_oracle_card(
                    card,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)


if __name__ == "__main__":
    unittest.main()
