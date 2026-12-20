from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import test_keep_permanents_by_type as stock
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.temporary_cast_rule_model import (
    NEXT_CLEANUP_CREATURE_OR_PLANESWALKER_CAPABILITY, ResolvedCastRestriction, TemporaryCastRestrictionSpec,
)
from scripts.build_test_database import build_fixture_database


CARD = "Single Combat"
FIXTURE = "keep-creature-or-planeswalker-cards.json"
CATEGORY = "creature or planeswalker"


class KeepCreatureOrPlaneswalkerTests(InheritedNativeFixture, unittest.TestCase):
    choice = stock.KeepPermanentsByTypeTests.choice
    keep = stock.KeepPermanentsByTypeTests.keep
    reject = stock.KeepPermanentsByTypeTests.reject
    start = stock.KeepPermanentsByTypeTests.start
    zone = stock.KeepPermanentsByTypeTests.zone

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "single-keep.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", fixtures / FIXTURE], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Keep one and wait", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def trimmed_session(self, seed):
        game = self.session(seed)
        for player in game.state.players.values():
            for card in tuple(player.zones["hand"])[3:]:
                game.engine.move_card(card, "library", reason="Seeded test hand")
        return game

    def restriction(self, game):
        rule, = (effect for effect in game.state.continuous_effects
                 if isinstance(effect, ResolvedCastRestriction) and effect.restriction.ends_at_next_cleanup)
        return rule

    def wait_for_main(self, game, player, turn):
        def is_main(current):
            return (current.state.active_player == player and current.state.phase == "precombat_main"
                    and current.state.players[player].turns_begun >= turn
                    and current.state.pending_decision is not None and current.state.pending_decision.kind == "priority")

        for _ in range(len(game.state.players) + 2):
            turn_sequence = game.state.turn_sequence
            self.until(game, lambda current: is_main(current) or current.state.turn_sequence > turn_sequence)
            if is_main(game):
                return
        self.fail(f"Did not reach {player}'s main phase in turn {turn}")

    def assert_cast_blocked(self, game, player, card):
        self.priority(game, player)
        legal = game.packet("pilot:" + player, full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertNotIn("cast:" + card.ref, {item["id"] for item in legal})
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + player, {"action_id": "cast:" + card.ref, "pay": "auto"})
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_closed_spell_keeps_the_exact_pair_and_historical_versions(self):
        card = self.db.lookup(CARD, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(["choose_permanents_to_keep_by_type", "prohibit_casting_until_end_of_turn"],
                         [effect["op"] for effect in node.effects])
        self.assertIsNone(node.target_schema)
        self.assertIn(NEXT_CLEANUP_CREATURE_OR_PLANESWALKER_CAPABILITY, node.capability_dependencies)
        for original, changed in (("a creature or planeswalker", "a creature and a planeswalker"),
                                  ("the end of your next turn", "your next turn")):
            with self.subTest(changed=changed):
                near = replace(card, oracle_text=card.oracle_text.replace(original, changed))
                self.assertTrue(compile_oracle_card(near, **options).material_residuals)
        for old in (TemporaryCastRestrictionSpec("all", "creature"),
                    TemporaryCastRestrictionSpec("opponents", schema_version=2)):
            with self.subTest(version=old.schema_version):
                journal = ResolvedCastRestriction("rule", "source", 0, "A", old, duration=old.duration)
                saved = journal.to_dict()
                self.assertNotIn("controller_cleanup_turn", saved)
                self.assertEqual(journal, ResolvedCastRestriction.from_dict(saved))
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        capability = next(row for row in raw["capabilities"]
                          if row["id"] == NEXT_CLEANUP_CREATURE_OR_PLANESWALKER_CAPABILITY)
        capability.update(status="blocked", blockers=["Next-turn cleanup authority was withdrawn"])
        narrowed = CapabilityRegistry(raw)
        narrowed.mark_evidence_verified(self.registry.evidence_fingerprint)
        self.assertTrue(compile_oracle_card(card, **{**options, "capability_registry": narrowed}).material_residuals)

    def test_original_spell_collects_one_public_choice_per_eligible_player_then_sacrifices_together(self):
        game = self.trimmed_session(65310201)
        add = self.add
        source = add(game.engine, CARD, zone="hand")
        keeper = add(game.engine, "Jace Beleren")
        keeper.counters["loyalty"] = 3
        bear = add(game.engine, "Grizzly Bears")
        myr = add(game.engine, "Darksteel Myr", seat="B")
        lion = add(game.engine, "Savannah Lions", seat="B")
        untouched = add(game.engine, "Sol Ring", seat="C")
        last = add(game.engine, "Grizzly Bears", seat="D", ref="last-eligible")
        hidden = add(game.engine, "Opt", seat="D", zone="hand", ref="hidden-keep-control")
        self.start(game, source, mana={"C": 3, "W": 2})
        self.assertEqual([], self.choice(game, "A", "A", CATEGORY, [keeper.ref, bear.ref]))
        self.reject(game, "A", [keeper.ref, bear.ref])
        self.reject(game, "B", [keeper.ref])
        self.keep(game, "A", keeper.ref)
        previous = self.choice(game, "B", "B", CATEGORY, [myr.ref, lion.ref])
        self.assertEqual([keeper.ref], [item["permanent"] for item in previous])
        self.keep(game, "B", myr.ref)
        previous = self.choice(game, "D", "D", CATEGORY, [last.ref])
        self.assertEqual([keeper.ref, myr.ref], [item["permanent"] for item in previous])
        self.assertEqual(("battlefield", "battlefield"), (self.zone(game, bear), self.zone(game, lion)))
        for seat in "ABC":
            self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        game = self.replay(game, load=True)
        self.keep(game, "D", last.ref)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("graveyard", "graveyard"), (self.zone(game, bear), self.zone(game, lion)))
        for card in (keeper, myr, untouched, last):
            self.assertEqual("battlefield", self.zone(game, card))
        self.assertEqual("A", self.restriction(game).controller)
        self.replay(game, load=True)

    def timing_setup(self, seed):
        game = self.trimmed_session(seed)
        source = self.add(game.engine, CARD, zone="hand")
        yours = self.add(game.engine, "Grizzly Bears", zone="hand")
        opposing = self.add(game.engine, "Jace Beleren", seat="B", zone="hand")
        unaffected = self.add(game.engine, "Sol Ring", seat="B", zone="hand")
        for index in range(3):
            self.add(game.engine, "Island", seat="B", ref=f"timing-mana-{index}")
        self.add(game.engine, "Forest", ref="first-creature-mana")
        self.add(game.engine, "Forest", ref="second-creature-mana")
        self.start(game, source, mana={"C": 3, "W": 2})
        self.assertIsNone(self.resolve(game))
        return game, yours, opposing, unaffected

    def test_cast_restriction_includes_the_next_controller_turn_and_expires_in_its_cleanup(self):
        game, yours, opposing, unaffected = self.timing_setup(65310202)
        next_turn = game.state.players["A"].turns_begun + 1
        self.assertEqual(next_turn, self.restriction(game).controller_cleanup_turn)
        self.assert_cast_blocked(game, "A", yours)
        first_opposing_turn = game.state.players["B"].turns_begun + 1
        self.wait_for_main(game, "B", first_opposing_turn)
        self.assert_cast_blocked(game, "B", opposing)
        self.cast(game, "B", unaffected)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", self.zone(game, unaffected))
        self.wait_for_main(game, "A", next_turn)
        self.assert_cast_blocked(game, "A", yours)
        game = self.replay(game, load=True)
        self.wait_for_main(game, "B", first_opposing_turn + 1)
        self.assertFalse(any(isinstance(effect, ResolvedCastRestriction) for effect in game.state.continuous_effects))
        self.cast(game, "B", opposing)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", self.zone(game, opposing))
        self.replay(game, load=True)

    def test_departed_controller_leaves_a_restriction_until_their_absent_turn_boundary(self):
        game, _, opposing, _ = self.timing_setup(65310203)
        self.priority(game, "A")
        result = game.act("pilot:A", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(game.state.players["A"].in_game)
        first_opposing_turn = game.state.players["B"].turns_begun + 1
        self.wait_for_main(game, "B", first_opposing_turn)
        self.assertEqual("A", self.restriction(game).controller)
        self.assert_cast_blocked(game, "B", opposing)
        game = self.replay(game, load=True)
        self.wait_for_main(game, "B", first_opposing_turn + 1)
        self.assertFalse(any(isinstance(effect, ResolvedCastRestriction) for effect in game.state.continuous_effects))
        self.cast(game, "B", opposing)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)
