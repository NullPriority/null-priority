"""Batch 11 Wave 3: Dwindle, Essence Flare, Dystopia, Gleam of Resistance, Flying Crane Technique, Gideon, Martial Paragon."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.affected_player_sacrifice_templates import fixed_affected_player_sacrifice_effect_template
from quorune.compiler.fixed_effect_clause_sequences import fixed_effect_clause_sequence_template
from quorune.compiler.program_generation import generated_programs
from quorune.compiler.scheduled_player_triggers import scheduled_player_result
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import _effect_template, compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class Batch11Wave3Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b11-w3.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/b11-w3-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Batch 11 Wave 3 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _assert_b11_w3_requires_capability(self, record, capability_id):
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

    def _clear_hands(self, game):
        for card in list(game.state.cards.values()):
            if card.zone == "hand":
                game.engine.move_card(card.object_id, "library", reason="test clear hand")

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

    def test_b11_w3_cards_compile_exact_and_trusted_and_fail_closed(self):
        cases = (
            ("Dwindle", 3, "attachment.reference.current_or_lki"),
            ("Essence Flare", 3, "counter.producer.fixed_attached_effect"),
            ("Dystopia", 2, "choice.affected_player.fixed_sacrifice"),
            ("Gleam of Resistance", 2, "continuous.resolution.controller_creature_stats_then_untap"),
            ("Flying Crane Technique", 1, "resolution.effect_sequence.fixed_clauses"),
            ("Gideon, Martial Paragon", 3, "resolution.effect_sequence.fixed_clauses"),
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
                self._assert_b11_w3_requires_capability(record, required_cap)

    def test_b11_w3_negative_template_guards(self):
        self.assertIsNone(
            fixed_affected_player_sacrifice_effect_template(
                "Target player sacrifices a green or green permanent of their choice."
            )
        )
        self.assertIsNone(
            fixed_affected_player_sacrifice_effect_template(
                "Target player sacrifices a green or white creature of their choice."
            )
        )
        self.assertIsNone(
            fixed_effect_clause_sequence_template(
                "Untap all creatures you control. They untap.",
                compile_clause=lambda text: _effect_template(text, card_name="Test"),
            )
        )
        self.assertIsNone(
            fixed_effect_clause_sequence_template(
                "Creatures you control get +1/+2 until end of turn. Untap all creatures.",
                compile_clause=lambda text: _effect_template(text, card_name="Test"),
            )
        )
        from types import SimpleNamespace
        from quorune.compiler.scheduled_player_triggers import scheduled_player_binding_spec

        raw = scheduled_player_binding_spec(
            "At the beginning of the upkeep of enchanted creature's controller, put a stun counter on that creature."
        )
        self.assertIsNotNone(raw)
        binding = SimpleNamespace(
            event=SimpleNamespace(value=raw.event),
            active_zone=raw.active_zone,
            body=raw.body,
            variant=raw.variant,
            template_id=raw.template_id,
            mechanic=raw.mechanic,
            event_condition=raw.condition,
            public_capabilities=raw.capabilities,
        )
        self.assertIsNone(
            scheduled_player_result(
                binding,
                binding.body,
                effect_template=_effect_template,
                card_name="Essence Flare",
            )
        )

    def test_b11_w3_dwindle_destroys_blocking_enchanted_creature_not_attacking_and_replays(self):
        game = self.session(71130101)
        game.state.config.semantic_policy = "trusted_only"
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="enc-bear")
        dwindle = self.add(game.engine, "Dwindle", seat="A", ref="dwindle")
        self._attach_aura(game, dwindle, bear)
        self.assert_closed(game, dwindle)
        attacker = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", ref="atk-hound")
        for creature in (bear, attacker):
            creature.entered_battlefield_turn_sequence = -1
            creature.acquired_control_turn_count = -1

        # Negative: attacking with enchanted creature does NOT trigger Dwindle.
        own_bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="own-enc-bear")
        own_dwindle = self.add(game.engine, "Dwindle", seat="A", ref="own-dwindle")
        self._attach_aura(game, own_dwindle, own_bear)
        own_bear.entered_battlefield_turn_sequence = -1
        own_bear.acquired_control_turn_count = -1
        self.prepare(game, actor="A", active="A", mana={})
        self.checkpoint(game)
        self.attack(game, [(own_bear, "B"), (attacker, "B")])
        self.assertEqual(0, self.trigger_count(game, own_dwindle))
        self.assertEqual("battlefield", game.state.cards[own_bear.object_id].zone)

        # Positive: blocking with enchanted creature triggers Dwindle, destroys it, and keeps attacker blocked.
        self.until(game, lambda g: g.state.pending_decision and g.state.pending_decision.kind == "combat.blockers")
        blocked = game.act("pilot:B", {"action_id": "block", "blocks": {bear.ref: attacker.ref}})
        self.assertTrue(blocked.ok, blocked.summary)
        self.until(game, lambda g: self.trigger_count(g, dwindle) == 1)
        self.resolve(game)
        game.engine._stabilize()
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[own_bear.object_id].zone)
        self.assertEqual(40, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_b11_w3_essence_flare_adds_minus_toughness_counter_on_enchanted_controller_upkeep_and_replays(self):
        game = self.session(71130102)
        game.state.config.semantic_policy = "trusted_only"
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="flare-bear")
        flare = self.add(game.engine, "Essence Flare", seat="A", ref="flare")
        self._attach_aura(game, flare, bear)
        self.assert_closed(game, flare)
        game.engine._stabilize()
        self.assertEqual((4, 2), self._pt(game, bear))

        # Positive 1: enchanted creature's controller B's upkeep adds one -0/-1 counter (4/1).
        self._clear_hands(game)
        self.prepare(game, actor="A", active="A", mana={})
        self.checkpoint(game)
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        self.assertEqual(1, self.trigger_count(game, flare))
        self.resolve(game)
        self.assertEqual(1, game.state.cards[bear.object_id].counters.get("-0/-1", 0))
        self.assertEqual((4, 1), self._pt(game, bear))

        # Negative: Aura controller A's upkeep does NOT trigger Essence Flare.
        self.until(game, lambda g: g.state.active_player == "A" and g.state.step == "upkeep")
        self.assertEqual(0, self.trigger_count(game, flare))
        self.assertEqual(1, game.state.cards[bear.object_id].counters.get("-0/-1", 0))

        # Positive 2: second B upkeep adds second -0/-1 counter -> 0 toughness -> SBA graveyard.
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        self.resolve(game)
        game.engine._stabilize()
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)

    def test_b11_w3_dystopia_forces_green_or_white_permanent_sacrifice_and_rejects_colorless_and_replays(self):
        game = self.session(71130103)
        game.state.config.semantic_policy = "trusted_only"
        dystopia = self.add(game.engine, "Dystopia", seat="A", ref="dystopia")
        self.assert_closed(game, dystopia)
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-green")
        hound = self.add(game.engine, "Isamaru, Hound of Konda", seat="B", ref="b-white")
        ring = self.add(game.engine, "Sol Ring", seat="B", ref="b-colorless")
        self.prepare(game, actor="A", active="A", mana={})
        self.checkpoint(game)

        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        self.assertEqual(1, self.trigger_count(game, dystopia))
        self.resolve(game)
        decision = game.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual("choice.apnap", decision.kind)
        options = set(game.packet("pilot:B", full=True)["decision"]["ctx"]["options"])
        self.assertIn(bear.ref, options)
        self.assertIn(hound.ref, options)
        self.assertNotIn(ring.ref, options)
        bad = game.act("pilot:B", {"action_id": "choose", "cards": [ring.ref]})
        self.assertFalse(bad.ok)
        good = game.act("pilot:B", {"action_id": "choose", "cards": [hound.ref]})
        self.assertTrue(good.ok, good.summary)
        self.resolve(game)
        self.assertEqual("graveyard", game.state.cards[hound.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[ring.object_id].zone)
        self.replay(game, load=True)

    def test_b11_w3_gleam_of_resistance_pumps_and_untaps_own_creatures_only_and_replays(self):
        game = self.session(71130104)
        game.state.config.semantic_policy = "trusted_only"
        gleam = self.add(game.engine, "Gleam of Resistance", seat="A", zone="hand", ref="gleam")
        self.assert_closed(game, gleam)
        own = self.add(game.engine, "Grizzly Bears", seat="A", ref="own-bear")
        opp = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-bear")
        own.tapped = True
        opp.tapped = True
        self.prepare(game, actor="A", active="A", mana={"W": 1, "C": 4})
        self.checkpoint(game)

        self.cast_for(game, "A", gleam)
        self.resolve(game)
        self.assertFalse(game.state.cards[own.object_id].tapped)
        self.assertEqual((3, 4), self._pt(game, own))
        self.assertTrue(game.state.cards[opp.object_id].tapped)
        self.assertEqual((2, 2), self._pt(game, opp))
        self.replay(game, load=True)

    def test_b11_w3_flying_crane_technique_untaps_and_grants_keywords_to_own_creatures_only_and_replays(self):
        game = self.session(71130105)
        game.state.config.semantic_policy = "trusted_only"
        crane = self.add(game.engine, "Flying Crane Technique", seat="A", zone="hand", ref="crane")
        self.assert_closed(game, crane)
        own = self.add(game.engine, "Grizzly Bears", seat="A", ref="own-bear")
        opp = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-bear")
        own.tapped = True
        opp.tapped = True
        self.prepare(game, actor="A", active="A", mana={"U": 1, "R": 1, "W": 1, "C": 3})
        self.checkpoint(game)

        self.cast_for(game, "A", crane)
        self.resolve(game)
        self.assertFalse(game.state.cards[own.object_id].tapped)
        own_kw = {k.casefold() for k in game.engine._combat_keywords(game.state.cards[own.object_id])}
        opp_kw = {k.casefold() for k in game.engine._combat_keywords(game.state.cards[opp.object_id])}
        self.assertIn("flying", own_kw)
        self.assertIn("double strike", own_kw)
        self.assertTrue(game.state.cards[opp.object_id].tapped)
        self.assertNotIn("flying", opp_kw)
        self.assertNotIn("double strike", opp_kw)
        self.replay(game, load=True)

    def test_b11_w3_gideon_martial_paragon_plus_two_untaps_and_pumps_own_creatures_only_and_replays(self):
        game = self.session(71130106)
        game.state.config.semantic_policy = "trusted_only"
        gideon = self.add(game.engine, "Gideon, Martial Paragon", seat="A", ref="gideon")
        gideon.counters["loyalty"] = 5
        self.assert_closed(game, gideon)
        own = self.add(game.engine, "Grizzly Bears", seat="A", ref="own-bear")
        opp = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-bear")
        own.tapped = True
        opp.tapped = True
        self.prepare(game, actor="A", active="A", mana={})
        self.checkpoint(game)

        start_loyalty = game.state.cards[gideon.object_id].counters.get("loyalty", 0)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        plus_two = next(
            (a for a in actions if a.get("id", "").startswith(f"activate:{gideon.ref}:")),
            None,
        )
        self.assertIsNotNone(plus_two, f"No Gideon activate action in {actions}")
        if any("+2" in json.dumps(a) for a in actions if a.get("id", "").startswith(f"activate:{gideon.ref}:")):
            plus_two = next(
                a for a in actions
                if a.get("id", "").startswith(f"activate:{gideon.ref}:") and "+2" in json.dumps(a)
            )
        activated = game.act("pilot:A", {"action_id": plus_two["id"]})
        self.assertTrue(activated.ok, activated.summary)
        self.resolve(game)
        self.assertEqual(start_loyalty + 2, game.state.cards[gideon.object_id].counters.get("loyalty", 0))
        self.assertFalse(game.state.cards[own.object_id].tapped)
        self.assertEqual((3, 3), self._pt(game, own))
        self.assertTrue(game.state.cards[opp.object_id].tapped)
        self.assertEqual((2, 2), self._pt(game, opp))
        self.replay(game, load=True)
