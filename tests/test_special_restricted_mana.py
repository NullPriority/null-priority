"""CR 106.6, 116.2, 702.6. Check actual payment, including the post-load path."""

import json
from pathlib import Path
import tempfile
import unittest

import scenario_protocol_fixture as scenario
from common import ROOT, minimal_card_record
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import bound_native_database_setup
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject_unchanged
from quorune.activation_mana_restriction_text import _mana_spend_restriction
from quorune.mana_restrictions import (
    ability_mana_spend_context, mana_restriction_allows, spell_mana_spend_context,
)
from quorune.record import authoritative_state_hash


class SpecialRestrictedManaTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="restricted.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "special-restricted-mana-cards.json",
        ),
        deck_name="Restricted",
    )

    def play(self, game, action, **fields):
        self.priority(game, "A")
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action, **fields})

    def produce(self, game, source, **fields):
        card = game.state.cards[source.object_id]
        ability, = [a for a in game.engine._activated_abilities(card) if a.mana_spend_restriction]
        self.play(game, f"activate:{card.ref}:{ability.ability_id}", **fields)
        self.assertTrue(game.state.cards[card.object_id].tapped)

    def test_reject_wrong_action_or_incomplete_restriction(self):
        for tail in ("turn permanents face down", "activate an equip ability",
                     "turn permanents face up or cast them", "turn permanents face up. Draw a card."):
            self.assertIsNone(_mana_spend_restriction("Add {R}. Spend this mana only to " + tail))
        equipment = "Artifact — Equipment"
        self.assertFalse(mana_restriction_allows("equipment_spell_or_equip",
                                                ability_mana_spend_context(equipment)))
        self.assertFalse(mana_restriction_allows("equipment_spell_or_equip",
                                                spell_mana_spend_context("Artifact")))
        self.assertTrue(mana_restriction_allows("equipment_spell_or_equip",
                                               spell_mana_spend_context(equipment)))
        self.assertFalse(mana_restriction_allows("turn_face_up_only", "mana-turn-face-up-v1;extra"))

    def test_face_up_payment_survives_load_and_cannot_cast(self):
        game = self.session(106611)
        zealot = self.add(game.engine, "Overgrown Zealot")
        zealot.acquired_control_turn_count = -1
        morph = self.add(game.engine, "Lumithread Field", zone="hand")
        spell = self.add(game.engine, "Generic Bound Body", zone="hand")
        scenario.prepare_checkpoint(self, game, zealot, mana={"C": 3})
        self.play(game, "cast-morph:" + morph.ref)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[morph.object_id].face_down)
        self.produce(game, zealot, mana_output={"W": 2})
        game = self.replay(game, load=True)
        self.priority(game, "A")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "cast:" + spell.ref, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, "turn-face-up:" + morph.ref)
        self.assertFalse(game.state.cards[morph.object_id].face_down)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("W", 0))
        self.replay(game, load=True)

    def test_equipment_spell_and_equip_both_accept_restricted_mana(self):
        for cast in (True, False):
            with self.subTest(cast=cast):
                game = self.session(106612 + int(cast))
                source = self.add(game.engine, "Freya Crescent")
                source.acquired_control_turn_count = -1
                weapon = self.add(game.engine, "Bonesplitter", zone="hand" if cast else "battlefield")
                scenario.prepare_checkpoint(self, game, source, mana={})
                self.produce(game, source)
                game = self.replay(game, load=True)
                if cast:
                    self.play(game, "cast:" + weapon.ref, pay="auto")
                else:
                    self.priority(game, "A")
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    equip, = [a for a in actions if a["id"].startswith(f"activate:{weapon.ref}:")]
                    self.play(game, equip["id"], targets=[source.ref], pay="auto")
                self.assertIsNone(self.resolve(game))
                card = game.state.cards[weapon.object_id]
                self.assertEqual("battlefield", card.zone)
                if not cast:
                    self.assertEqual(source.object_id, card.attached_to)
                self.assertEqual(0, game.state.players["A"].mana_pool.get("R", 0))
                self.replay(game, load=True)


class CreatureSubtypeSpendTests(InheritedNativeFixture, unittest.TestCase):
    """CR 106.6. The spell must be both a creature and the specified subtype."""

    play = SpecialRestrictedManaTests.play
    produce = SpecialRestrictedManaTests.produce

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_bound_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        path = root / "subtype-spending.json"
        haven_id = "acc9c16a-5e72-43bd-87e1-56a16aa892f5"
        land = {
            "mana_cost": "", "cmc": 0.0, "layout": "normal", "colors": [], "color_identity": [], "faces": [],
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "produced_mana": ["B", "C", "G", "R", "U", "W"],
            "legalities": {
                "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
                "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal", "legacy": "legal",
                "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "not_legal",
                "paupercommander": "not_legal", "penny": "legal", "pioneer": "legal", "predh": "not_legal",
                "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
                "timeless": "legal", "tlr": "legal", "vintage": "legal",
            },
        }
        payload = {
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": [
                {
                    **land, "oracle_id": "249fdd3e-376c-4ec2-a612-4353e0e61ee2", "name": "The Seedcore",
                    "type_line": "Land — Sphere", "released_at": "2023-02-10", "keywords": ["Corrupted"],
                    "oracle_text": (
                        "{T}: Add {C}.\n"
                        "{T}: Add one mana of any color. Spend this mana only to cast Phyrexian creature spells.\n"
                        "Corrupted — {T}: Target 1/1 creature gets +2/+1 until end of turn. "
                        "Activate only if an opponent has three or more poison counters."
                    ),
                },
                {
                    **land, "oracle_id": haven_id, "name": "Haven of the Spirit Dragon",
                    "type_line": "Land", "released_at": "2026-10-02", "keywords": [],
                    "oracle_text": (
                        "{T}: Add {C}.\n"
                        "{T}: Add one mana of any color. Spend this mana only to cast a Dragon creature spell.\n"
                        "{2}, {T}, Sacrifice this land: Return target Dragon creature card or Ugin planeswalker card "
                        "from your graveyard to your hand."
                    ),
                },
            ],
            "rulings": [{
                "oracle_id": haven_id, "published_at": "2015-02-25", "source": "wotc",
                "comment": (
                    "The mana produced by Haven of the Spirit Dragon's second ability can be used to pay for any "
                    "additional or alternative costs (such as dash costs) involved in casting a Dragon creature spell."
                ),
            }],
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
        witnesses = [
            write_fixture_card_subset(fixtures, root, filename, [name])
            for filename, name in (
                ("declared-attack-recipient-damage-cards.json", "Dragon Hatchling"),
                ("incubate-cards.json", "Furnace Gremlin"),
                ("kicked-entry-triggers.json", "Verix Bladewing"),
                ("bandits-talent-cards.json", "Mountain"),
            )
        ]
        database = root / "subtype-spending.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", path, *witnesses], database)
        finish_bound_native_database(cls, database, deck_name="Creature subtype spending")

    def test_singular_and_plural_retain_both_creature_type_and_subtype(self):
        from quorune.semantic_runtime.mana_abilities import fixed_mana_specs_from_descriptors

        for name, subtype in (("The Seedcore", "Phyrexian"), ("Haven of the Spirit Dragon", "Dragon")):
            with self.subTest(source=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = self.assert_shared_capability_required(card.oracle_id, "mana.activated.restricted_fixed_output")
                self.assertEqual((), ir.material_residuals)
                node, = (n for n in ir.faces[0].nodes if n.template_id == "activated-mana-restricted-fixed-output-v1")
                self.assertEqual(2, node.span.line)
                self.assertEqual(card.oracle_text.splitlines()[1], card.oracle_text[node.span.start:node.span.end])
                spec, = fixed_mana_specs_from_descriptors(node.handlers)
                self.assertEqual("mana-restriction-v1|spell.creature_subtypes_any=" + subtype.lower(),
                                 spec.spend_restriction)
                self.assertTrue(mana_restriction_allows(
                    spec.spend_restriction, spell_mana_spend_context("Artifact Creature — " + subtype)))
                self.assertFalse(mana_restriction_allows(
                    spec.spend_restriction, spell_mana_spend_context("Kindred Instant — " + subtype)))
                self.assertFalse(mana_restriction_allows(
                    spec.spend_restriction, ability_mana_spend_context("Creature — " + subtype)))

    def test_unrecognized_subtypes_or_extra_qualifiers_stay_residual(self):
        from quorune.oracle_ir import compile_oracle_card

        for tail in ("Imaginary creature spells.", "a Phyrexian creature spells.",
                     "Phyrexian creature spells from your graveyard.", "Phyrexian creature spells. Draw a card."):
            with self.subTest(tail=tail):
                text = "{T}: Add one mana of any color. Spend this mana only to cast " + tail
                self.assertIsNone(_mana_spend_restriction(text))
                card = minimal_card_record(
                    oracle_id="fixture:subtype-spending", name="Unrepresented land", mana_cost="",
                    mana_value=0.0, type_line="Land", oracle_text=text,
                )
                ir = compile_oracle_card(card, capability_registry=self.registry)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)
                self.assertFalse(any(n.handlers for n in ir.faces[0].nodes))

    def test_restricted_red_pays_only_the_matching_creature_after_reload(self):
        # Both creatures cost {1}{R}. The Forest covers only the generic portion.
        for index, (land, allowed, denied) in enumerate((
            ("The Seedcore", "Furnace Gremlin", "Dragon Hatchling"),
            ("Haven of the Spirit Dragon", "Dragon Hatchling", "Furnace Gremlin"),
        )):
            with self.subTest(source=land):
                game = self.session(106620 + index)
                source = self.add(game.engine, land)
                forest = self.add(game.engine, "Forest")
                valid = self.add(game.engine, allowed, zone="hand")
                invalid = self.add(game.engine, denied, zone="hand")
                scenario.prepare_checkpoint(self, game, source)
                action = f"activate:{source.ref}:ab2"
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offer, = (row for row in actions if row["id"] == action)
                self.assertCountEqual([{c: 1} for c in "WUBRG"],
                                      [o["value"] for o in offer["choice_schema"]["mana_output"]["options"]])
                reject_unchanged(self, game, "pilot:A", {"action_id": action, "mana_output": {"C": 1}})
                self.produce(game, source, mana_output={"R": 1})
                self.assertFalse(game.state.stack)
                self.assertEqual(1, game.state.players["A"].mana_pool["R"])
                game = self.replay(game, load=True)
                reject_unchanged(self, game, "pilot:A", {"action_id": "cast:" + invalid.ref, "pay": "auto"})
                self.cast(game, "A", valid)
                self.assertIsNone(self.resolve(game))
                self.assertTrue(game.state.cards[forest.object_id].tapped)
                self.assertEqual("battlefield", game.state.cards[valid.object_id].zone)
                self.assertEqual("hand", game.state.cards[invalid.object_id].zone)
                self.assertEqual(0, game.state.players["A"].mana_pool["R"])
                for seat in "BCD":
                    self.assertNotIn(invalid.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                self.replay(game, load=True)

    def test_colorless_mode_remains_unrestricted(self):
        game = self.session(106622)
        sources = [self.add(game.engine, name) for name in ("The Seedcore", "Haven of the Spirit Dragon")]
        mentor = self.add(game.engine, "Generic Bound Mentor", zone="hand")
        scenario.prepare_checkpoint(self, game, *sources)
        for source in sources:
            self.play(game, f"activate:{source.ref}:ab1")
            self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(2, game.state.players["A"].mana_pool["C"])
        self.cast(game, "A", mentor)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[mentor.object_id].zone)
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self.replay(game, load=True)

    def test_dragon_restriction_covers_additional_kicker_cost(self):
        game = self.session(106623)
        source = self.add(game.engine, "Haven of the Spirit Dragon")
        dragon = self.add(game.engine, "Verix Bladewing", zone="hand")
        for index, name in enumerate(["Mountain"] * 2 + ["Forest"] * 4):
            self.add(game.engine, name, ref=f"payment-{index}")
        scenario.prepare_checkpoint(self, game, source, dragon)
        self.produce(game, source, mana_output={"U": 1})
        self.play(game, "cast:" + dragon.ref, pay="auto", cost_option="kicked")
        self.assertEqual(0, game.state.players["A"].mana_pool["U"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[dragon.object_id].zone)
        self.assertIn("Karox Bladewing", {c.printed_name for c in game.state.cards.values() if c.is_token})
        self.replay(game, load=True)

    def test_corrupted_checks_one_opponent_and_both_stats_until_cleanup(self):
        for index, case in enumerate(("below", "resolve", "grow_in_response")):
            with self.subTest(case=case):
                game = self.session(106624 + index)
                source = self.add(game.engine, "The Seedcore")
                wolf = self.add(game.engine, "Young Wolf", seat="B")
                wrong_power = self.add(game.engine, "Dragon Hatchling")
                wrong_toughness = self.add(game.engine, "Furnace Gremlin")
                game.state.players["A"].poison = 4
                game.state.players["B"].poison = 1
                game.state.players["C"].poison = 2 if case == "below" else 3
                if case == "grow_in_response":
                    growth = self.add(game.engine, "Generic Bound Growth", seat="B", zone="hand")
                    self.add(game.engine, "Forest", seat="B")
                scenario.prepare_checkpoint(self, game, source)
                command = {"action_id": f"activate:{source.ref}:ab3", "targets": [wolf.ref], "pay": "auto"}
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offers = [a for a in actions if a["id"] == command["action_id"]]
                if case == "below":
                    self.assertEqual([], offers)
                    reject_unchanged(self, game, "pilot:A", command)
                    continue
                offer, = offers
                self.assertEqual([wolf.ref], offer["target_schema"]["legal_refs"])
                for invalid in (wrong_power, wrong_toughness):
                    reject_unchanged(self, game, "pilot:A", {**command, "targets": [invalid.ref]})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                if case == "grow_in_response":
                    self.cast(game, "B", growth, [wolf.ref])
                self.assertIsNone(self.resolve(game))
                expected = (3, 3) if case == "grow_in_response" else (3, 2)
                self.assertEqual(expected, tuple(game.engine._numeric_stat(wolf.object_id, stat)
                                                 for stat in ("power", "toughness")))
                self.until(game, lambda current: current.state.active_player == "B" and current.state.step == "upkeep")
                self.assertEqual((1, 1), tuple(game.engine._numeric_stat(wolf.object_id, stat)
                                               for stat in ("power", "toughness")))
                self.replay(game, load=True)
