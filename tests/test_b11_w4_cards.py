"""Batch 11 Wave 4: Golgari Brownscale, Infernal Caretaker, Illusionary Armor, Tenacity (+ War Flare, Unstable Mutation siblings)."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_effect_clause_sequences import fixed_effect_clause_sequence_template
from quorune.compiler.fixed_public_event_trigger_bindings import fixed_public_event_binding_spec
from quorune.compiler.program_generation import generated_programs
from quorune.compiler.public_zone_move_templates import public_zone_move_effect_template
from quorune.compiler.target_announcement_bindings import target_announcement_binding_spec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import _effect_template, compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class Batch11Wave4Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b11-w4.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/b11-w4-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Batch 11 Wave 4 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _pt(self, game, card):
        return (
            game.engine._numeric_stat(card.object_id, "power"),
            game.engine._numeric_stat(card.object_id, "toughness"),
        )

    def _attach_aura(self, game, aura, target):
        game.state.cards[aura.object_id].attached_to = target.object_id
        target_card = game.state.cards[target.object_id]
        if aura.object_id not in target_card.attachments:
            target_card.attachments.append(aura.object_id)

    def _assert_b11_w4_requires_capability(self, record, capability_id):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == capability_id:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir = compile_oracle_card(
            record,
            capability_registry=demoted,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status, f"{record.name} should fail closed without {capability_id}")
        self.assertTrue(ir.material_residuals)

    def test_b11_w4_cards_compile_exact_and_trusted_and_fail_closed(self):
        cases = (
            ("Golgari Brownscale", 2, "trigger.event.normalized_zone_change"),
            ("Infernal Caretaker", 2, "zone.move.fixed_public_set"),
            ("Illusionary Armor", 3, "trigger.event.normalized_target_announcement"),
            ("Tenacity", 1, "resolution.effect_sequence.fixed_clauses"),
            ("War Flare", 1, "continuous.resolution.controller_creature_stats_then_untap"),
            ("Unstable Mutation", 3, "counter.producer.fixed_attached_effect"),
        )
        for name, program_count, required_cap in cases:
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                    trust_level="trusted",
                )
                self.assertEqual(program_count, len(programs))
                self.assertTrue(all(p.trust_level == "trusted" for p in programs))
                self._assert_b11_w4_requires_capability(record, required_cap)

    def test_b11_w4_negative_template_guards(self):
        self.assertIsNone(
            fixed_public_event_binding_spec(
                "When this card is put into your library from your graveyard, you gain 2 life.",
                card_name="Golgari Brownscale",
            )
        )
        self.assertIsNone(
            public_zone_move_effect_template(
                "Return all Zombie cards from your graveyard to their owners' hands."
            )
        )
        self.assertIsNone(
            public_zone_move_effect_template(
                "Return all Zombie cards from all graveyards to your hand."
            )
        )
        self.assertIsNone(
            target_announcement_binding_spec(
                "When enchanted permanent becomes the target of a spell or ability, sacrifice this Aura.",
                card_name="Illusionary Armor",
            )
        )
        self.assertIsNone(
            fixed_effect_clause_sequence_template(
                "Creatures you control get +1/+1 and gain lifelink until end of turn. Untap all creatures.",
                compile_clause=lambda text: _effect_template(text, card_name="Test"),
            )
        )

    def test_b11_w4_golgari_brownscale_gains_life_only_when_moved_to_hand_from_graveyard_and_replays(self):
        game = self.session(71140101)
        game.state.config.semantic_policy = "trusted_only"
        scale_exile = self.add(game.engine, "Golgari Brownscale", seat="A", zone="graveyard", ref="scale-exile")
        scale_hand = self.add(game.engine, "Golgari Brownscale", seat="A", zone="graveyard", ref="scale-hand")
        opp_scale = self.add(game.engine, "Golgari Brownscale", seat="B", zone="graveyard", ref="opp-scale")
        self.assert_closed(game, scale_hand)
        self.prepare(game, actor="A", active="A", mana={})

        # Negative 1: leaving graveyard to exile does NOT trigger.
        game.engine.move_card(scale_exile.object_id, "exile", reason="test exile", semantic_events=True)
        game.engine._stabilize()
        self.assertEqual(0, self.trigger_count(game, scale_exile))
        self.assertEqual(40, game.state.players["A"].life)

        # Negative 2: opponent's card leaving graveyard to hand does NOT gain A life.
        game.engine.move_card(opp_scale.object_id, "hand", reason="test opp return", semantic_events=True)
        game.engine._stabilize()
        self.assertEqual(40, game.state.players["A"].life)
        self.resolve(game)
        self.assertEqual(42, game.state.players["B"].life)
        self.assertEqual(40, game.state.players["A"].life)

        # Positive: A's Golgari Brownscale moving graveyard -> hand triggers and gains A 2 life.
        game.engine.move_card(scale_hand.object_id, "hand", reason="test return", semantic_events=True)
        game.engine._stabilize()
        self.assertEqual(1, self.trigger_count(game, scale_hand))
        self.checkpoint(game)
        self.resolve(game)
        self.assertEqual(42, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_b11_w4_infernal_caretaker_turn_face_up_returns_all_zombies_from_all_graveyards_and_replays(self):
        game = self.session(71140102)
        game.state.config.semantic_policy = "trusted_only"
        caretaker = self.add(game.engine, "Infernal Caretaker", seat="A", zone="hand", ref="caretaker")
        self.assert_closed(game, caretaker)
        own_zombie = self.add(game.engine, "Walking Corpse", seat="A", zone="graveyard", ref="own-zombie")
        opp_zombie = self.add(game.engine, "Walking Corpse", seat="B", zone="graveyard", ref="opp-zombie")
        own_bear = self.add(game.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="own-bear")
        self.prepare(game, actor="A", active="A", mana={"B": 1, "C": 6})
        self.checkpoint(game)

        # Cast face down with morph for {3}.
        cast_actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        morph_cast = next(
            a for a in cast_actions
            if a.get("id", "").startswith(f"cast:{caretaker.ref}:") or (
                caretaker.ref in a.get("id", "") and "morph" in json.dumps(a).casefold()
            )
        )
        res = game.act("pilot:A", {"action_id": morph_cast["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.resolve(game)
        self.assertTrue(game.state.cards[caretaker.object_id].face_down)

        # Turn face up for {3}{B}.
        turn_actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        face_up = next(a for a in turn_actions if "turn_face_up" in json.dumps(a).casefold() or caretaker.ref in a.get("id", ""))
        flipped = game.act("pilot:A", {"action_id": face_up["id"], "pay": "auto"})
        self.assertTrue(flipped.ok, flipped.summary)
        self.assertFalse(game.state.cards[caretaker.object_id].face_down)
        self.assertEqual(1, self.trigger_count(game, caretaker))
        self.resolve(game)

        self.assertEqual("hand", game.state.cards[own_zombie.object_id].zone)
        self.assertEqual("A", game.state.cards[own_zombie.object_id].controller)
        self.assertEqual("hand", game.state.cards[opp_zombie.object_id].zone)
        self.assertEqual("B", game.state.cards[opp_zombie.object_id].controller)
        self.assertEqual("graveyard", game.state.cards[own_bear.object_id].zone)
        self.replay(game, load=True)

    def test_b11_w4_illusionary_armor_sacrifices_when_enchanted_creature_targeted_not_other_and_replays(self):
        game = self.session(71140103)
        game.state.config.semantic_policy = "trusted_only"
        bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="enc-bear")
        other = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", ref="other-hound")
        armor = self.add(game.engine, "Illusionary Armor", seat="A", ref="armor")
        self._attach_aura(game, armor, bear)
        self.assert_closed(game, armor)
        bolt1 = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="bolt-other")
        bolt2 = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="bolt-enc")
        game.engine._stabilize()
        self.assertEqual((6, 6), self._pt(game, bear))

        # Negative: targeting another creature does NOT trigger Illusionary Armor.
        self.prepare(game, actor="B", active="B", mana={"R": 2})
        self.checkpoint(game)
        self.cast_for(game, "B", bolt1, targets=[other.ref])
        self.assertEqual(0, self.trigger_count(game, armor))
        self.resolve(game)
        self.assertEqual("battlefield", game.state.cards[armor.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)

        # Positive: targeting enchanted creature triggers and sacrifices Illusionary Armor before bolt resolves.
        self.cast_for(game, "B", bolt2, targets=[bear.ref])
        self.assertEqual(1, self.trigger_count(game, armor))
        self.resolve(game)
        self.assertEqual("graveyard", game.state.cards[armor.object_id].zone)
        # Bear dropped back to 2/2 and died to the 3 damage Lightning Bolt!
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)

    def test_b11_w4_tenacity_pumps_grants_lifelink_and_untaps_own_creatures_only_and_replays(self):
        game = self.session(71140104)
        game.state.config.semantic_policy = "trusted_only"
        tenacity = self.add(game.engine, "Tenacity", seat="A", zone="hand", ref="tenacity")
        self.assert_closed(game, tenacity)
        own = self.add(game.engine, "Grizzly Bears", seat="A", ref="own-bear")
        opp = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-bear")
        own.tapped = True
        opp.tapped = True
        self.prepare(game, actor="A", active="A", mana={"W": 1, "C": 3})
        self.checkpoint(game)

        self.cast_for(game, "A", tenacity)
        self.resolve(game)
        self.assertFalse(game.state.cards[own.object_id].tapped)
        self.assertEqual((3, 3), self._pt(game, own))
        own_kw = {k.casefold() for k in game.engine._combat_keywords(game.state.cards[own.object_id])}
        opp_kw = {k.casefold() for k in game.engine._combat_keywords(game.state.cards[opp.object_id])}
        self.assertIn("lifelink", own_kw)
        self.assertTrue(game.state.cards[opp.object_id].tapped)
        self.assertEqual((2, 2), self._pt(game, opp))
        self.assertNotIn("lifelink", opp_kw)
        self.replay(game, load=True)
