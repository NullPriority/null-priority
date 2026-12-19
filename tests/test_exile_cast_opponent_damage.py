"""The actual exile cast selects one complete opponent damage result."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as untap_fixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.cast_origin_replacement import EXILE_CAST_REPLACEMENT_VERSION
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


class ExileCastOpponentDamageTests(InheritedNativeFixture, unittest.TestCase):
    playing = untap_fixture.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "exile-cast-opponent-damage.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/exile-cast-opponent-damage-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Original or copied spell", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_complete_original_keeps_the_same_damage_set_and_independent_foretell(self):
        admitted, semantics = register_card(self.db, self.registry, "Delayed Blast Fireball")
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        card = self.db.lookup("Delayed Blast Fireball", fuzzy=False)
        programs = semantics.programs_for_oracle(card.oracle_id)
        self.assertTrue(any("foretell" in json.dumps(program.handlers).casefold() for program in programs))
        spell, = (program for program in programs if program.event == "resolve")
        condition, = spell.effects
        low, high = condition["otherwise_effects"][0], condition["effects"][0]
        self.assertEqual(EXILE_CAST_REPLACEMENT_VERSION, condition["schema_version"])
        self.assertEqual((2, 5), (low["amount"], high["amount"]))
        self.assertEqual({**low, "amount": 5}, high)
        self.assertIn("damage.batch.fixed_set", spell.capability_dependencies)
        changed_branch = deepcopy(condition)
        changed_branch["effects"][0]["groups"][0]["relation"] = "all"
        for modified in (changed_branch, {**condition, "cast_fact": True}):
            self.assertFalse(bind_semantic_program_runtime(
                replace(spell, effects=[modified]), capability_registry=self.registry,
                profile="commander_review",
            )["strict"])
        changed = replace(card, oracle_text=card.oracle_text.replace("cast from exile", "cast from your hand"))
        self.assertNotEqual("exact", compile_oracle_card(
            changed, capability_registry=self.registry, capability_profile="commander_review",
        ).status)

    def life(self, game):
        return tuple(game.state.players[seat].life for seat in "ABCD")

    def setup_creatures(self, game):
        own = self.add(game.engine, "Hill Giant", ref="fireball-own-creature")
        opponent = self.add(game.engine, "Hill Giant", seat="B", ref="fireball-opposing-creature")
        wurm = self.add(game.engine, "Plated Wurm", seat="C")
        return own, opponent, wurm

    def marked(self, game, cards):
        return [game.state.cards[card.object_id].marked_damage for card in cards]

    def test_actual_hand_cast_deals_two_to_each_current_opponent_and_their_creatures(self):
        game = self.session(61415011)
        spell = self.add(game.engine, "Delayed Blast Fireball", zone="hand")
        creatures = self.setup_creatures(game)
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 1, "R": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", spell)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((40, 38, 38, 38), self.life(game))
        self.assertEqual([0, 2, 2], self.marked(game, creatures))
        self.replay(game, load=True)

    def test_actual_impulse_cast_deals_five_and_its_stack_copy_deals_two_for_the_copy_controller(self):
        game = self.session(61415012)
        impulse = self.add(game.engine, "Reckless Impulse", zone="hand")
        spell = self.add(game.engine, "Delayed Blast Fireball", zone="library")
        copy_spell = self.add(game.engine, "Twincast", seat="B", zone="hand")
        own, opposing, wurm = self.setup_creatures(game)
        for card in (impulse, spell, copy_spell):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2, "R": 3})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        self.cast_for(game, "A", impulse, reserve={"C": 1, "R": 2})
        self.resolve_top(game)
        source = game.state.cards[spell.object_id]
        self.assertEqual(("exile", False), (source.zone, source.face_down))
        self.cast_for(game, "A", source)
        original = game.state.stack[-1]
        self.assertEqual("exile", original.context["cast_origin"])
        self.cast_for(game, "B", copy_spell, [original.ref])
        self.resolve_top(game)
        self.assertEqual(("spell_copy", "B"), (game.state.stack[-1].kind, game.state.stack[-1].controller))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((38, 40, 38, 38), self.life(game))
        self.assertEqual([2, 0, 2], self.marked(game, (own, opposing, wurm)))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((38, 35, 33, 33), self.life(game))
        self.assertEqual("battlefield", game.state.cards[own.object_id].zone)
        self.assertEqual(2, game.state.cards[own.object_id].marked_damage)
        for burned in (opposing, wurm):
            self.assertEqual("graveyard", game.state.cards[burned.object_id].zone)
        self.replay(game, load=True)

    def _foretell_pair(self, seed):
        game = self.playing(seed)
        spells = [self.add(game.engine, "Delayed Blast Fireball", zone="hand", ref=ref)
                  for ref in ("foretell-z", "foretell-a")]
        for spell in spells:
            self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 4})
        self.checkpoint(game)
        for spell in spells:
            self.priority(game, "A")
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            row, = (v for v in actions if v.get("action") == "stage_cast_lifecycle"
                    and v.get("card") == spell.ref)
            staged = game.act("pilot:A", {"action_id": row["id"], "pay": "auto"})
            self.assertTrue(staged.ok, staged.summary)
        self.assertNotIn(spells[0].printed_name, json.dumps(game.packet("spectator", full=True)))
        return self.replay(game, load=True), spells

    def _assert_foretell_disclosure(self, game, spells, reason):
        expected = [{"ref": card.ref, "name": card.printed_name, "oracle_id": card.oracle_id}
                    for card in spells]
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(viewer, full=True)
            row, = (event for event in packet["events"] if event["c"] == "card.reveal"
                    and event.get("d", {}).get("reason") in {"foretell_owner_left", "foretell_game_end"})
            self.assertTrue(row["pub"])
            self.assertEqual("A", row["a"])
            self.assertEqual(reason, row["d"]["reason"])
            self.assertEqual(expected, row["d"]["cards"])

    def test_foretell_departure_snapshot_is_owner_scoped_and_ordered(self):
        from quorune.errors import GameRuleError
        from quorune.rules.staged_cast_lifecycles import reveal_foretold_cards

        game, spells = self._foretell_pair(70214361)
        before = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            reveal_foretold_cards(game.engine, departing=None)
        reveal_foretold_cards(game.engine, departing=())
        reveal_foretold_cards(game.engine, departing=("B", "D"))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertNotIn(spells[0].printed_name, json.dumps(game.packet("pilot:C", full=True)))
        reveal_foretold_cards(game.engine, departing=("A", "D", "A"))
        self._assert_foretell_disclosure(game, spells, "foretell_owner_left")
        for spell in spells:
            card = game.state.cards[spell.object_id]
            self.assertEqual(("exile", True, ["A"]), (card.zone, card.face_down, card.known_to))

    def test_foretell_simultaneous_departure_keeps_other_owner_private(self):
        from quorune.cast_lifecycles import current_fixed_zone_cast_designation
        from quorune.rules.staged_cast_lifecycles import reveal_foretold_cards
        from quorune.zone_object_state import mark_fixed_zone_cast_designation

        game, spells = self._foretell_pair(70214364)
        first = current_fixed_zone_cast_designation(game.state.cards[spells[0].object_id])
        other = self.add(game.engine, spells[0].printed_name, seat="B", ref="other-exile", zone="exile")
        mark_fixed_zone_cast_designation(
            other, spec=first.lifecycle, turn_sequence=game.state.turn_sequence, viewers=game.engine.seats,
        )
        reveal_foretold_cards(game.engine, departing=("D", "A"))
        packets = {viewer: game.packet(viewer, full=True) for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator")}
        expected = [{"ref": card.ref, "name": card.printed_name, "oracle_id": card.oracle_id}
                    for card in spells]
        for viewer, packet in packets.items():
            row, = (event for event in packet["events"] if event["c"] == "card.reveal"
                    and event.get("d", {}).get("reason") in {"foretell_owner_left", "foretell_game_end"})
            self.assertTrue(row["pub"])
            self.assertEqual("A", row["a"])
            self.assertEqual("foretell_owner_left", row["d"]["reason"])
            self.assertEqual(expected, row["d"]["cards"])
        for viewer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            packet = packets[viewer]
            hidden, = packet["state"]["players"]["B"]["ex"]
            self.assertEqual("?", hidden["n"])
            self.assertTrue(hidden["foretold"])
            self.assertNotIn(other.ref, json.dumps(packet["events"]))

    def test_foretell_terminal_snapshot_ignores_undesignated_exile(self):
        from quorune.cast_lifecycles import FIXED_ZONE_CAST_DESIGNATION_FIELD
        from quorune.rules.staged_cast_lifecycles import reveal_foretold_cards
        from quorune.state_based_execution import commit_game_draw

        game, spells = self._foretell_pair(70214362)
        ordinary = game.state.cards[spells[1].object_id]
        del ordinary.annotations[FIXED_ZONE_CAST_DESIGNATION_FIELD]
        commit_game_draw(game.engine, reason="Draw")
        self._assert_foretell_disclosure(game, spells[:1], "foretell_game_end")
        self.assertTrue(ordinary.face_down)
        self.assertEqual(["A"], ordinary.known_to)

    def test_foretell_terminal_snapshot_rejects_stale_incarnation(self):
        from quorune.cast_lifecycles import FIXED_ZONE_CAST_DESIGNATION_FIELD
        from quorune.rules.staged_cast_lifecycles import reveal_foretold_cards
        from quorune.state_based_execution import commit_game_win

        game, spells = self._foretell_pair(70214363)
        stale = game.state.cards[spells[0].object_id]
        stale.annotations[FIXED_ZONE_CAST_DESIGNATION_FIELD]["logical_object_id"] = "previous-object"
        commit_game_win(game.engine, "C")
        self._assert_foretell_disclosure(game, spells[1:], "foretell_game_end")

    def test_actual_foretell_stays_private_until_paid_on_a_later_turn_and_deals_five(self):
        game = self.playing(61415013)
        spell = self.add(game.engine, "Delayed Blast Fireball", zone="hand")
        creatures = self.setup_creatures(game)
        for index, name in enumerate(("Mountain", "Mountain", "Wastes", "Wastes", "Wastes", "Wastes")):
            self.add(game.engine, name, ref=f"fireball-foretell-mana-{index}")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        row, = (value for value in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                if value.get("action") == "stage_cast_lifecycle" and value.get("card") == spell.ref)
        staged = game.act("pilot:A", {"action_id": row["id"], "pay": "auto"})
        self.assertTrue(staged.ok, staged.summary)
        source = game.state.cards[spell.object_id]
        self.assertEqual(("exile", True, ["A"]), (source.zone, source.face_down, source.known_to))
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(viewer, full=True)
            self.assertNotIn(spell.printed_name, json.dumps(packet))
            [concealed] = packet["state"]["players"]["A"]["ex"]
            self.assertEqual({"id": source.ref, "n": "?", "fd": 1, "foretold": True, "foretell_order": source.zone_timestamp}, concealed)
            [event] = [event for event in packet["events"] if event["c"] == "card.foretell"]
            self.assertTrue(event["pub"])
            self.assertEqual("Foretold a card face down in exile.", event["s"])
            self.assertNotIn(source.ref, json.dumps(event))
        self.assertIn(spell.printed_name, json.dumps(game.packet("pilot:A", full=True)))
        self.priority(game, "A")
        before = authoritative_state_hash(game.state)
        early = game.act("pilot:A", {"action_id": "cast:" + source.ref, "from": "exile",
                                     "cost_option": "foretell", "pay": "auto"})
        self.assertFalse(early.ok, early.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.until(game, lambda current: current.state.active_player == "B" and current.state.step == "upkeep")
        self.priority(game, "A")
        source = game.state.cards[spell.object_id]
        offer = self.action(game, "A", source)
        self.assertIn("foretell", {option["id"] for option in offer["cost_options"]})
        cast = game.act("pilot:A", {"action_id": offer["id"], "from": "exile",
                                    "cost_option": "foretell", "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.assertEqual("exile", game.state.stack[-1].context["cast_origin"])
        public = game.packet("spectator", full=True)
        self.assertEqual([], public["state"]["players"]["A"]["ex"])
        self.assertEqual("exile", public["state"]["stack"][0]["trace"]["origin"])
        [event] = [event for event in public["events"] if event["c"] == "stack.cast"]
        self.assertTrue(event["s"].endswith("Delayed Blast Fireball from exile."))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((40, 35, 35, 35), self.life(game))
        self.assertEqual("battlefield", game.state.cards[creatures[0].object_id].zone)
        self.assertEqual("graveyard", game.state.cards[creatures[1].object_id].zone)
        self.assertEqual("graveyard", game.state.cards[creatures[2].object_id].zone)
        self.replay(game, load=True)
