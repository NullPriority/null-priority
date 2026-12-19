"""Runtime witnesses for predefined tokens, spell copies and duration boundaries."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from public_state_action_support import PublicStateActionFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_agent_of_treachery_native as theft
from test_reconcile261_06 import runtime


class ArtifactCostTests(PublicStateActionFixture, unittest.TestCase):
    def check_cost(self, seed, producer, subtype, mana, expected):
        game = self.session(seed)
        source = self.add(game.engine, producer, zone="hand", ref="artifact-producer")
        action = self.ready(game, source, mana)
        self.checkpoint(game)
        self.assertTrue(game.act("pilot:A", {"action_id": action["id"], "pay": "auto"}).ok)
        self.assertIsNone(self.resolve(game))
        token, = (c for c in game.state.cards.values()
                  if c.is_token and c.printed_name == subtype + " Token" and c.zone == "battlefield")
        data = game.engine._effective_card_data(token)
        self.assertFalse(data["colors"])
        self.assertIn("Artifact", data["type_line"].split())
        self.assertIn(subtype, data["type_line"].split())
        ability, = game.engine._activated_abilities(token)
        self.assertEqual({"GENERIC": expected}, {k: v for k, v in ability.mana.items() if v})
        self.assertTrue(ability.tap_source)
        self.assertTrue(ability.sacrifice_source)
        self.assertEqual(subtype == "Mutagen", bool(ability.sorcery_speed))
        while game.state.priority_player != "A":
            self.assertTrue(game.act(game.pending_principals()[0], {"action_id": "pass"}).ok)
        command = {"action_id": f"activate:{token.ref}:{ability.ability_id}", "pay": "auto"}
        if subtype == "Mutagen":
            command["targets"] = [source.ref]
        before = sum(game.state.players["A"].mana_pool.values())
        self.assertTrue(game.act("pilot:A", command).ok)
        self.assertEqual(expected, before - sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual("outside", game.state.cards[token.object_id].zone)
        paid = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(paid, authoritative_state_hash(game.state))
        self.replay(game, load=True)

    def test_lander_colorless_artifact_cost(self):
        self.check_cost(2641201, "Galactic Wayfarer", "Lander", {"C": 6, "G": 3}, 2)

    def test_mutagen_colorless_artifact_cost(self):
        self.check_cost(2641202, "Crustacean Commando", "Mutagen", {"C": 4, "U": 4}, 1)


class ResolutionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "resolution.sqlite3"
        files = (
            "bound-effect-program-cards", "edhrec-c9-originals", "impending-cards",
            "ojer-taq-cards", "aggregated-zone-event-triggers",
            "fixed-three-controlled-permanent-spell-copies-cards",
        )
        build_fixture_database([ROOT / "tests/fixtures" / (name + ".json") for name in files], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Resolution", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_heartwood_rejects_blue_then_taps_once_for_red(self):
        game = self.session(2641203)
        source = self.add(game.engine, "Aerid Konstrari", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 1, "R": 1, "G": 2})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        token, = (c for c in game.state.cards.values() if c.is_token and c.printed_name == "Heartwood")
        data = game.engine._effective_card_data(token)
        self.assertEqual({"R", "G"}, set(data["colors"]))
        self.assertTrue({"Artifact", "Heartwood"} <= set(data["type_line"].split()))
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"].startswith(f"activate:{token.ref}:"))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": action["id"], "mana_output": {"U": 1}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(game.state.cards[token.object_id].tapped)
        command = {"action_id": action["id"], "mana_output": {"R": 1}}
        self.assertTrue(game.act("pilot:A", command).ok)
        self.assertTrue(game.state.cards[token.object_id].tapped)
        self.assertEqual({"R": 1}, {k: v for k, v in game.state.players["A"].mana_pool.items() if v})
        self.assertFalse(game.state.stack)
        paid = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(paid, authoritative_state_hash(game.state))
        self.replay(game, load=True)

    def test_vigor_doubles_created_soldiers_but_not_resolving_bear_copy(self):
        game = self.session(2641204)
        vigor = self.add(game.engine, "Primal Vigor", seat="D")
        bear = self.add(game.engine, "Grizzly Bears", zone="hand")
        copier = self.add(game.engine, "Double Major", zone="hand")
        alarm = self.add(game.engine, "Raise the Alarm", zone="hand")
        for card in (vigor, copier, alarm):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2, "G": 2, "U": 1, "W": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", bear, reserve={"G": 1, "U": 1, "C": 1, "W": 1})
        self.cast_for(game, "A", copier, [game.state.stack[-1].ref], reserve={"C": 1, "W": 1})
        self.resolve_top(game)
        game = self.replay(game, load=True)
        copied = game.state.stack[-1]
        self.assertEqual("spell_copy", copied.kind)
        copied_card = game.state.cards[copied.card_object_id]
        from quorune.stack_resolution_authority_model import permanent_entry_counter
        expected_counter = permanent_entry_counter(
            copied_card.zone_change_counter, game.state.permanent_entry_identity_version
        )
        expected_identity = f"{copied_card.object_id}@{expected_counter}"

        def tokens():
            return [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]

        engine = game.engine
        with patch.object(type(engine), "_dispatch_semantic_event",
                          autospec=True, side_effect=type(engine)._dispatch_semantic_event) as dispatch:
            self.resolve_top(game)
            entrant, = tokens()
            self.assertEqual(expected_identity, entrant.logical_object_id)
            self.assertEqual(bear.oracle_id, entrant.oracle_id)
            self.assertEqual(2, engine._numeric_stat(entrant.object_id, "power"))
            events = [call.args[1] for call in dispatch.call_args_list if len(call.args) > 1]
            self.assertIn("permanent.enter", events)
            self.assertNotIn("token.created", events)
            self.assertIsNone(self.resolve(game))
            dispatch.reset_mock()
            self.cast(game, "A", alarm)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(4, sum(c.object_id != entrant.object_id for c in tokens()))
            self.assertIn("token.created", [call.args[1] for call in dispatch.call_args_list if len(call.args) > 1])
        self.replay(game, load=True)

    def test_growth_changes_stats_only_on_resolution_and_untap_survives_cleanup(self):
        for countered in (True, False):
            with self.subTest(countered=countered):
                game = self.session(2641205)
                body = self.add(game.engine, "Generic Bound Body")
                body.tapped = True
                spell = self.add(game.engine, "Generic Bound Growth", zone="hand")
                counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
                self.prepare(game, mana={"G": 1})
                game.state.players["B"].mana_pool.update(U=2)
                self.checkpoint(game)
                self.cast(game, "A", spell, [body.ref])
                self.assertEqual(2, game.engine._numeric_stat(body.object_id, "power"))
                self.assertFalse(game.state.continuous_effects)
                if countered:
                    self.cast(game, "B", counter, [game.state.stack[-1].ref])
                self.assertIsNone(self.resolve(game))
                self.assertFalse(game.state.stack)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertEqual(countered, game.state.cards[body.object_id].tapped)
                self.assertEqual(not countered, bool(game.state.continuous_effects))
                game = self.replay(game, load=True)
                self.assertEqual(2 if countered else 4, game.engine._numeric_stat(body.object_id, "power"))
                turn = game.state.turn_sequence
                self.until(game, lambda g: g.state.turn_sequence > turn)
                self.assertEqual(2, game.engine._numeric_stat(body.object_id, "power"))
                self.assertFalse(game.state.continuous_effects)
                self.assertEqual(countered, game.state.cards[body.object_id].tapped)
                self.replay(game, load=True)


class DurationTests(unittest.TestCase):
    def test_agent_outlasts_two_cleanups_while_act_expires_at_first(self):
        with runtime(theft.AgentOfTreacheryNativeTests) as fixture:
            game, agent, cards, _, bounce, _ = fixture.after_two_gains(2641206)
            fixture.cast(game, "B", bounce, [agent.ref])
            self.assertIsNone(fixture.resolve(game))
            self.assertEqual(("A", "A", "D"), fixture.controllers(game, cards))
            for seat in ("B", "C"):
                fixture.until(game, lambda g: g.state.active_player == seat)
                self.assertEqual(("A", "C", "D"), fixture.controllers(game, cards))
                self.assertEqual("hand", fixture.current(game, agent).zone)
                game = fixture.replay(game, load=True)
