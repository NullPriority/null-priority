"""Actual cast, private replacement and composed Cipher discard-result witnesses."""
import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import cipher_fixture as fixtures
from common import DB_PATH, ROOT
from quorune.carddb import CardDatabase
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from session_fixture_support import make_filler_deck
from scripts.build_test_database import build_fixture_database
from fixture_db_support import attach_fixture_db_deck


DISCARD_TYPES_SPELL = "Occult Epiphany"
DISCARD_TYPES_ID = "6df1c314-b97b-4bbc-8b7e-a07785347a49"


class DiscardResultNativeTests(fixtures.CipherFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'discard-results.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/discard-result-cards.json',
            ROOT / 'tests/fixtures/public-negative-supertype-cards.json'], path)
        attach_fixture_db_deck(cls, path, 'Discard results', commander='Isamaru, Hound of Konda')

    def hands(self, s, sizes):
        for player in 'ABCD':
            for oid in tuple(s.state.players[player].zones['hand']):s.engine.move_card(oid, 'library', log=False)
            for index in range(sizes.get(player, 0)):
                self.add(s.engine, 'Divination', seat=player, zone='hand', ref=f'private-{player}-{index}')

    def _discard_scene(self, seed, *, hand=(), permanents=(), response=None, dredge=False, library=None):
        # Exercise the configured pinned or compact database. Keep the historical Cipher deck separate.
        self.db = self.enterContext(CardDatabase(DB_PATH))
        self.deck = make_filler_deck("Discard results", "Isamaru, Hound of Konda", "Plains", 30)
        game = self.session(seed)
        self.hands(game, {})
        if library is not None:
            for oid in tuple(game.state.players["A"].zones["library"])[library:]:
                game.engine.move_card(oid, "graveyard", log=False, reason="Short library")
        spell = self.add(game.engine, DISCARD_TYPES_SPELL, zone="hand", ref="discard-spell")
        self.assertEqual(DISCARD_TYPES_ID, spell.oracle_id)
        self.assert_closed(game, spell)
        for index, name in enumerate(hand):
            self.add(game.engine, name, zone="hand", ref=f"private-keep-{index}")
        for index, (name, seat) in enumerate(permanents):
            self.add(game.engine, name, seat=seat, ref=f"board-{index}")
        if response:
            reply = self.add(game.engine, response, zone="hand", seat="B", ref="discard-response")
            self.assert_closed(game, reply)
            game.state.players["B"].mana_pool["U"] = 2
        if dredge:
            self.add(game.engine, "Life from the Loam", zone="graveyard", ref="replacement-dredge")
        return game, spell

    def _discard_cast(self, game, spell, x):
        scenario.prepare_checkpoint(self, game, mana={"U": 1, **({"C": x} if x else {})})
        action = self.action(game, "A", spell)
        command = {"action_id": action["id"], "x": x, "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "x": x + 1})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        item, = game.state.stack
        self.assertEqual((x, "A", [], "spell"), (item.x_value, item.controller, item.targets, item.kind))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        return item.ref

    @staticmethod
    def _spirits(game):
        return [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]

    def _discard_offer(self, game, seat="A"):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", [seat]), (pending.kind, pending.actors))
        self.assertEqual(["pilot:" + seat], game.pending_principals())
        return game.packet("pilot:" + seat, full=True)["decision"]["legal_actions"][0]["choice_schema"]

    def _discard_reject(self, game, actor, command):
        count = len(game.commands)
        prior = game.state.pending_decision.continuation
        result = assert_rejected_action_preserves_state_hash(self, game, actor, command)
        self.assertFalse(result.state_changed)
        self.assertEqual(count, len(game.commands))
        self.assertEqual(prior, game.state.pending_decision.continuation)

    def test_discard_types_announce_zero_and_paid_x(self):
        for x in (0, 1):
            with self.subTest(x=x):
                game, spell = self._discard_scene(701091000 + x, hand=("Divination",))
                before = tuple(game.state.players["A"].zones["library"])
                self._discard_cast(game, spell, x)
                game = self.replay(game, load=True)
                if x:
                    self.assertIn("private-keep-0", self._discard_offer(game)["legal_refs"])
                    self.choose_as(game, "A", cards=["private-keep-0"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(len(before) - x, len(game.state.players["A"].zones["library"]))
                self.assertEqual(1, len(game.state.players["A"].zones["hand"]))
                self.assertEqual(x, len(self._spirits(game)))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)

    def test_discard_types_countering_and_copy(self):
        for reply in ("Counterspell", "Twincast"):
            with self.subTest(reply=reply):
                game, spell = self._discard_scene(701091005, hand=("Ornithopter",), response=reply)
                original = self._discard_cast(game, spell, 1)
                before = {s: len(game.state.players[s].zones["library"]) for s in "AB"}
                self.cast_for(game, "B", game.state.cards["fixture:discard-response"], [original])
                self.resolve_top(game)
                self.assertEqual(0, sum(game.state.players["B"].mana_pool.values()))
                if reply == "Twincast":
                    copy = game.state.stack[-1]
                    self.assertEqual(("spell_copy", "B", 1), (copy.kind, copy.controller, copy.x_value))
                    self.assertNotEqual(copy.ref, original)
                    copied, = self._discard_offer(game, "B")["legal_refs"]
                    self.choose_as(game, "B", cards=[copied])
                    self.assertEqual([original], [row.ref for row in game.state.stack])
                    self.assertEqual(["B"], [token.controller for token in self._spirits(game)])
                    self.assertEqual(before["A"], len(game.state.players["A"].zones["library"]))
                    game = self.replay(game, load=True)
                    self.assertIn("private-keep-0", self._discard_offer(game)["legal_refs"])
                    self.choose_as(game, "A", cards=["private-keep-0"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                for seat in "AB":
                    self.assertEqual(before[seat] - int(reply == "Twincast"),
                                     len(game.state.players[seat].zones["library"]))
                self.assertCountEqual(["B", "A", "A"] if reply == "Twincast" else [],
                                      [token.controller for token in self._spirits(game)])
                self.assertEqual("hand" if reply == "Counterspell" else "graveyard",
                                 game.state.cards["fixture:private-keep-0"].zone)
                self.replay(game, load=True)

    def test_discard_types_draw_then_select(self):
        game, spell = self._discard_scene(701091010, hand=("Divination",))
        self._discard_cast(game, spell, 2)
        library = game.state.players["A"].zones["library"]
        drawn = [game.state.cards[oid].ref for oid in library[-2:]]
        start = len(game.state.events)
        choice = self._discard_offer(game)
        self.assertEqual((2, 2), (choice["minimum"], choice["maximum"]))
        self.assertCountEqual(["private-keep-0", *drawn], choice["legal_refs"])
        self.assertEqual(["A", "A"], [e.actor for e in game.state.events[start:] if e.code == "card.draw"])
        self.assertFalse(self._spirits(game))
        selected = ["private-keep-0", drawn[1]]
        self.choose_as(game, "A", cards=selected)
        self.assertEqual("bottom_to_top", self._discard_offer(game)["order"])
        self.choose_as(game, "A", cards=selected)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([drawn[0]], [game.state.cards[oid].ref for oid in game.state.players["A"].zones["hand"]])
        self.assertEqual(2, len(self._spirits(game)))
        self.replay(game, load=True)

    def test_discard_types_draw_replacement_and_short_library(self):
        game, spell = self._discard_scene(701091020, dredge=True)
        before = len(game.state.players["A"].zones["library"])
        self._discard_cast(game, spell, 2)
        self.assertEqual("draw.replacement", self.resolve(game).kind)
        self.assertEqual([], game.state.players["A"].zones["hand"])
        self.assertFalse(self._spirits(game))
        game = self.replay(game, load=True)
        self.choose_as(game, "A", choice="replacement-dredge")
        # Dredge 3 replaces only draw one. Draw two still occurs before the discard.
        choice = self._discard_offer(game)
        self.assertEqual(before - 4, len(game.state.players["A"].zones["library"]))
        self.assertEqual(2, len(choice["legal_refs"]))
        self.assertIn("replacement-dredge", choice["legal_refs"])
        self.choose_as(game, "A", cards=choice["legal_refs"])
        self.choose_as(game, "A", cards=self._discard_offer(game)["legal_refs"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(self._spirits(game)))
        self.replay(game, load=True)

        game, spell = self._discard_scene(701091021, hand=("Memnite",), library=1)
        self._discard_cast(game, spell, 2)
        hand = self._discard_offer(game)["legal_refs"]
        self.assertEqual(2, len(hand))
        self.assertFalse(game.state.players["A"].zones["library"])
        self.assertIn("A", game.engine.active_seats)
        self.choose_as(game, "A", cards=hand)
        self.assertEqual("bottom_to_top", self._discard_offer(game)["order"])
        self.assertIn("A", game.engine.active_seats)
        game = self.replay(game, load=True)
        start = len(game.state.events)
        self.choose_as(game, "A", cards=hand)
        self.assertNotIn("A", game.engine.active_seats)
        codes = [event.code for event in game.state.events[start:]]
        self.assertLess(codes.index("token.create"), codes.index("player.eliminated"))
        self.replay(game, load=True)

    def test_discard_types_short_hand_and_replacements(self):
        game, spell = self._discard_scene(701091030, permanents=(("Spirit of the Labyrinth", "B"),))
        self._discard_cast(game, spell, 3)
        before = len(game.state.players["A"].zones["library"])
        hand = self._discard_offer(game)["legal_refs"]
        self.assertEqual(1, len(hand))
        self.assertEqual(before - 1, len(game.state.players["A"].zones["library"]))
        self._discard_reject(game, "pilot:A", {"action_id": "choose", "cards": []})
        self.choose_as(game, "A", cards=hand)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.players["A"].zones["hand"])
        self.assertEqual(1, len(self._spirits(game)))
        self.replay(game, load=True)

        for sources in ((("Rest in Peace", "B"),), (("Dauthi Voidwalker", "B"), ("Dauthi Voidwalker", "C"))):
            with self.subTest(replacements=sources):
                game, spell = self._discard_scene(701091031, hand=("Ornithopter",), permanents=sources)
                self._discard_cast(game, spell, 1)
                self._discard_offer(game)
                self.choose_as(game, "A", cards=["private-keep-0"])
                if len(sources) == 2:
                    self.assertEqual("replacement.order", self.resolve(game).kind)
                    self.assertFalse(self._spirits(game))
                    self.assertEqual("hand", game.state.cards["fixture:private-keep-0"].zone)
                    game = self.replay(game, load=True)
                    # The spell itself can also have a destination replacement.
                    for _ in range(4):
                        if game.state.pending_decision.kind != "replacement.order":
                            break
                        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                        self.choose_as(game, "A", replacement=options[0]["id"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("exile", game.state.cards["fixture:private-keep-0"].zone)
                self.assertEqual(2, len(self._spirits(game)))
                self.replay(game, load=True)

        # Mutation control only. Suppress the move to verify that selection alone cannot create Spirits.
        game, spell = self._discard_scene(701091032, hand=("Memnite",))
        self._discard_cast(game, spell, 1)
        self._discard_offer(game)
        restored = self.replay(game, load=True)
        with patch.object(game.engine, "move_objects_simultaneously_intent", return_value=()) as prevented:
            self.choose_as(game, "A", cards=["private-keep-0"])
        prevented.assert_called_once()
        self.assertEqual("hand", game.state.cards["fixture:private-keep-0"].zone)
        self.assertFalse(self._spirits(game))
        self.choose_as(restored, "A", cards=["private-keep-0"])
        self.assertEqual(2, len(self._spirits(restored)))
        self.replay(restored, load=True)

    def test_discard_types_skipped_draw_response_and_replay(self):
        # Plagiarize still skips the draws when its controller leaves. It never
        # cancels the following instruction to discard as many as possible.
        for hand, spirits in (((), 0), (("Memnite",), 2)):
            with self.subTest(hand=hand):
                game, spell = self._discard_scene(701091033 + len(hand), hand=hand, response="Plagiarize")
                game.state.players["B"].mana_pool.update({"U": 1, "C": 3})
                original = self._discard_cast(game, spell, 2)
                before = tuple(game.state.players["A"].zones["library"])
                self.cast_for(game, "B", game.state.cards["fixture:discard-response"], ["A"])
                self.assertEqual(2, len(game.state.stack))
                self.resolve_top(game)
                self.assertEqual([original], [item.ref for item in game.state.stack])
                self.assertTrue(any(e.code == "draw.replacement.created" for e in game.state.events))
                self.priority(game, "B")
                scenario.accepted_action(self, game.act, "pilot:B", {
                    "action_id": "concede", "confirm_concede": True,
                })
                self.assertNotIn("B", game.engine.active_seats)
                self.assertEqual([original], [item.ref for item in game.state.stack])
                game = self.replay(game, load=True)
                start = len(game.state.events)
                if hand:
                    choice = self._discard_offer(game)
                    # ObjectChoice omits both bounds when exactly one card is required.
                    self.assertEqual((1, 1), (choice.get("minimum", 1), choice.get("maximum", 1)))
                    self.assertEqual(["private-keep-0"], list(choice["legal_refs"]))
                    self._discard_reject(game, "pilot:A", {"action_id": "choose", "cards": []})
                    self.choose_as(game, "A", cards=["private-keep-0"])
                    self.assertEqual("graveyard", game.state.cards["fixture:private-keep-0"].zone)
                self.assertIsNone(self.resolve(game))
                self.assertFalse(any(e.code == "card.draw" for e in game.state.events[start:]))
                self.assertEqual(before, tuple(game.state.players["A"].zones["library"]))
                self.assertFalse(game.state.players["A"].zones["hand"])
                self.assertEqual(len(hand), len(tuple(game.engine._current_turn_history("card_discarded"))))
                self.assertEqual(spirits, len(self._spirits(game)))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)

    def test_discard_types_hidden_replacement_and_public_control(self):
        # Both destinations commit a discard. An unrevealed card sent to a
        # hidden zone contributes no defined types, even for its controller.
        for destination, label, spirits in (
            ("library", "on top of your library", 0),
            ("graveyard", "into your graveyard", 2),
        ):
            with self.subTest(destination=destination):
                game, spell = self._discard_scene(
                    701091035, hand=("Memnite",), permanents=(("Library of Leng", "A"),),
                )
                self.assert_closed(game, game.state.cards["fixture:board-0"])
                original = self._discard_cast(game, spell, 1)
                card = game.state.cards["fixture:private-keep-0"]
                identity = card.logical_object_id
                self.assertIn(card.ref, self._discard_offer(game)["legal_refs"])
                self.choose_as(game, "A", cards=[card.ref])
                pending = self.resolve(game)
                self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
                self.assertEqual([original], [item.ref for item in game.state.stack])
                self.assertEqual("hand", game.state.cards[card.object_id].zone)
                self.assertFalse(tuple(game.engine._current_turn_history("card_discarded")))
                self.assertFalse(self._spirits(game))
                game = self.replay(game, load=True)
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                option, = (row["id"] for row in options if label in row["label"])
                self.choose_as(game, "A", replacement=option)
                self.assertIsNone(self.resolve(game))
                event, = game.engine._current_turn_history("card_discarded")
                self.assertEqual(("A", identity), (event.actor, event.object_incarnation))
                moved = game.state.cards[card.object_id]
                self.assertEqual(destination, moved.zone)
                self.assertNotEqual(identity, moved.logical_object_id)
                applied, = (row for row in game.state.events if row.code == "replacement.apply"
                            and row.details.get("object") == moved.ref)
                if destination == "library":
                    self.assertEqual({"A", "analyst"}, set(applied.visibility))
                    self.assertEqual(moved.object_id, game.state.players["A"].zones["library"][-1])
                    self.assertEqual(["A"], moved.known_to)
                    for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                        packet = json.dumps(game.packet(viewer, full=True))
                        self.assertNotIn("Memnite", packet)
                        self.assertNotIn(moved.ref, packet)
                else:
                    self.assertTrue({"A", "B", "C", "D", "spectator"} <= set(applied.visibility))
                self.assertEqual(spirits, len(self._spirits(game)))
                self.replay(game, load=True)

    def test_discard_types_distinct_types_and_supertypes(self):
        from quorune.semantic_runtime.intents import MoveObjectsSimultaneouslyIntent
        from quorune.zone_trigger_events import ZoneTransitionKind

        for names, expected in (
            (("Plains", "Forest"), 1),
            (("Ornithopter", "Memnite"), 2),
            (("Isamaru, Hound of Konda", "Grizzly Bears", "Forest"), 2),
            (("Ornithopter", "Sol Ring", "Forest", "Divination"), 4),
        ):
            with self.subTest(cards=names):
                game, spell = self._discard_scene(701091040, hand=names)
                old = self.add(game.engine, "Counterspell", zone="hand", ref="earlier-instant")
                game.engine.move_objects_simultaneously_intent(MoveObjectsSimultaneouslyIntent(
                    actor="A", object_refs=(old.ref,), expected_zones=("hand",), destination="graveyard",
                    reason="Earlier discard", transition_kind=ZoneTransitionKind.DISCARD,
                ))
                self._discard_cast(game, spell, len(names))
                hand = self._discard_offer(game)["legal_refs"]
                selected = [f"private-keep-{index}" for index in range(len(names))]
                self.assertTrue(set(selected) <= set(hand))
                self.choose_as(game, "A", cards=selected)
                self.assertCountEqual(selected, self._discard_offer(game)["legal_refs"])
                self.choose_as(game, "A", cards=selected)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(expected, len(self._spirits(game)))
                self.replay(game, load=True)

    def test_discard_types_order_and_replay(self):
        game, spell = self._discard_scene(701091050, hand=("Ornithopter", "Divination"))
        original = self._discard_cast(game, spell, 2)
        self._discard_offer(game)
        selection = ["private-keep-0", "private-keep-1"]
        self.choose_as(game, "A", cards=selection)
        schema = self._discard_offer(game)
        self.assertEqual("bottom_to_top", schema["order"])
        self.assertCountEqual(selection, schema["legal_refs"])
        self.assertEqual([original], [row.ref for row in game.state.stack])
        self.assertFalse(self._spirits(game))
        self.assertTrue(all(game.state.cards["fixture:" + ref].zone == "hand" for ref in selection))
        game = self.replay(game, load=True)
        for cards in (selection[:1], selection[:1] * 2, [selection[0], "foreign"]):
            with self.subTest(order=cards):
                self._discard_reject(game, "pilot:A", {"action_id": "choose", "cards": cards})
        self.choose_as(game, "A", cards=selection[::-1])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["fixture:private-keep-1", "fixture:private-keep-0", spell.object_id],
                         game.state.players["A"].zones["graveyard"][-3:])
        self.assertEqual(3, len(self._spirits(game)))
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.replay(game, load=True)

    def test_discard_types_spirit_characteristics_and_evasion(self):
        game, spell = self._discard_scene(701091060, hand=("Forest",), permanents=(
            ("Fervor", "A"), ("Grizzly Bears", "B"), ("Wind Drake", "B"),
        ))
        self._discard_cast(game, spell, 1)
        self._discard_offer(game)
        self.choose_as(game, "A", cards=["private-keep-0"])
        self.assertIsNone(self.resolve(game))
        spirit, = self._spirits(game)
        self.assertEqual(("A", "A", "Spirit Token", False),
                         (spirit.owner, spirit.controller, spirit.printed_name, spirit.tapped))
        data = game.engine._effective_card_data(spirit)
        self.assertEqual({"W"}, set(data["colors"]))
        self.assertEqual(("1", "1"), (str(data["power"]), str(data["toughness"])))
        types, subtypes, _ = game.engine._type_parts(data["type_line"])
        self.assertEqual(({"creature"}, {"spirit"}), (types, subtypes))
        self.assertIn("flying", game.engine._combat_keywords(spirit))
        self.attack(game, [(spirit, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        self._discard_reject(game, "pilot:B", {"action_id": "block", "blocks": {"board-1": spirit.ref}})
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {"board-2": spirit.ref}})
        self.assertEqual([game.state.cards["fixture:board-2"].object_id], game.state.combat.blockers[spirit.object_id])
        self.replay(game, load=True)

    def test_discard_types_token_replacement(self):
        for owners, expected in ((("B",), 2), (("A",), 4), (("A", "A"), 8)):
            with self.subTest(controllers=owners):
                game, spell = self._discard_scene(
                    701091070, hand=("Ornithopter",),
                    permanents=tuple(("Doubling Season", seat) for seat in owners),
                )
                self._discard_cast(game, spell, 1)
                self._discard_offer(game)
                self.choose_as(game, "A", cards=["private-keep-0"])
                if len(owners) == 2:
                    self.assertEqual("replacement.order", self.resolve(game).kind)
                    self.assertFalse(self._spirits(game))
                    self.assertEqual("graveyard", game.state.cards["fixture:private-keep-0"].zone)
                    game = self.replay(game, load=True)
                    options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                    self.choose_as(game, "A", replacement=options[-1]["id"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual([("A", "A")] * expected, [(t.owner, t.controller) for t in self._spirits(game)])
                self.assertEqual(1, len(tuple(game.engine._current_turn_history("card_discarded"))))
                self.replay(game, load=True)

    def test_discard_types_privacy_rollback_and_replay(self):
        game, spell = self._discard_scene(701091080, hand=("Memnite", "Divination", "Counterspell"))
        foreign = self.add(game.engine, "Forest", seat="B", zone="hand", ref="foreign-land")
        self._discard_cast(game, spell, 2)
        offered = self._discard_offer(game)["legal_refs"]
        self.assertNotIn(foreign.ref, offered)
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(viewer, full=True)
            self.assertIsNone(packet.get("decision"))
            for ref in offered:
                self.assertNotIn(ref, json.dumps(packet))
        selected = ["private-keep-0", "private-keep-1"]
        command = {"action_id": "choose", "cards": selected}
        for actor in ("pilot:B", "spectator"):
            self._discard_reject(game, actor, command)
        for invalid in ({"cards": []}, {"cards": selected[:1]}, {"cards": selected[:1] * 2},
                        {"cards": offered}, {"cards": [selected[0], foreign.ref]}, {"count": 1},
                        {"selected_types": True}, {"card_types": ["land"]}, {"quantity": 99}):
            with self.subTest(fields=invalid):
                self._discard_reject(game, "pilot:A", {**command, **invalid})
        stale = self.replay(game, load=True)
        stale.state.cards["fixture:private-keep-0"].zone_change_counter += 1
        self._discard_reject(stale, "pilot:A", command)
        game = self.replay(game, load=True)
        cap = game.packet("pilot:A", full=True)["decision"]["cap"]
        self.choose_as(game, "A", cards=selected)
        self.assertEqual("bottom_to_top", self._discard_offer(game)["order"])
        self._discard_reject(game, "pilot:A", {**command, "cap": cap})
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(viewer, full=True))
            for ref in offered:
                self.assertNotIn(ref, packet)
        game = self.replay(game, load=True)
        from quorune.rules import discard_results

        committed = discard_results.committed_discard_types

        def interrupt(*args):
            result = committed(*args)
            self.assertEqual(("artifact", "creature", "sorcery"), result.card_types)
            raise GameRuleError("Interrupted after discard and before creation")

        with patch.object(discard_results, "committed_discard_types", side_effect=interrupt) as reached:
            self._discard_reject(game, "pilot:A", command)
        reached.assert_called_once()
        self.assertFalse(self._spirits(game))
        self.assertTrue(all(game.state.cards["fixture:" + ref].zone == "hand" for ref in selected))
        self.choose_as(game, "A", cards=selected)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, len(self._spirits(game)))
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            projected = json.dumps(game.packet(viewer, full=True))
            self.assertNotIn("private-keep-2", projected)
            self.assertIn("Spirit Token", projected)
        self.replay(game, load=True)

    def test_discard_types_source_and_dependency_controls(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        from test_controller_creature_keyword_absence import register_card

        self.db = self.enterContext(CardDatabase(DB_PATH))
        record = self.db.lookup(DISCARD_TYPES_SPELL, fuzzy=False)
        expected = ("Draw X cards, then discard X cards. Create a 1/1 white Spirit creature token with flying "
                    "for each card type among cards discarded this way.")
        self.assertEqual((DISCARD_TYPES_ID, "Instant", "{X}{U}", expected),
                         (record.oracle_id, record.type_line, record.mana_cost, record.oracle_text))
        profile = "commander_review"
        compiled = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        node, = compiled.faces[0].nodes
        self.assertEqual((0, len(expected), expected), (node.span.start, node.span.end, node.text))
        self.assertEqual("announced-draw-discard-distinct-types-v1", node.template_id)
        outcome, semantics = register_card(self.db, self.registry, DISCARD_TYPES_SPELL)
        self.assertTrue(outcome["strict_capability_ready"], outcome["blockers"])
        card = compile_best_available_card_program(
            self.db, record, semantic_registry=semantics, capability_registry=self.registry, capability_profile=profile,
        )
        ability, = card.to_dict()["abilities"]
        self.assertEqual([{"effect_index": 1, "operation": "discard_hands_then_draw"}], ability["choices"])
        self.assertEqual(node.to_dict()["span"], ability["source_span"])
        program, = semantics.programs_for_oracle(record.oracle_id)
        draw, discard = program.effects
        self.assertEqual(("draw", "discard_hands_then_draw", 10),
                         (draw["op"], discard["op"], discard["schema_version"]))
        self.assertEqual(draw["count"], discard["count"])
        self.assertEqual(1, draw["count"]["coefficient"])
        self.assertEqual(("$controller", "$controller", ["$controller"]),
                         (draw["player"], discard["actor"], discard["players"]))

        def strict(candidate):
            return bind_semantic_program_runtime(candidate, capability_registry=self.registry, profile=profile)

        self.assertTrue(strict(program)["strict"])
        for effects in (
            [draw], [discard], [discard, draw], [draw, discard, draw],
            [{**draw, "count": 2}, discard], [{**draw, "private": False}, discard],
            [draw, {**discard, "count": 0}], [draw, {**discard, "actor": "B"}],
            [draw, {**discard, "players": ["B"]}], [draw, {**discard, "schema_version": True}],
            [draw, {**discard, "_selected_discards": []}], [draw, {**discard, "quantity": 9}],
        ):
            with self.subTest(effects=effects):
                self.assertFalse(strict(replace(program, effects=effects))["strict"])
        for candidate in (
            replace(record, mana_cost="{U}"), replace(record, oracle_text=expected.replace("discard X", "discard two")),
            replace(record, oracle_text=expected.replace("card type", "creature type")),
            replace(record, oracle_text=expected.replace("white Spirit", "black Spirit")),
            replace(record, oracle_text=expected.replace(" with flying", "")),
            replace(record, oracle_text=expected + " Repeat this process forever."),
        ):
            with self.subTest(text=candidate.oracle_text, cost=candidate.mana_cost):
                denied = compile_oracle_card(candidate, capability_registry=self.registry, capability_profile=profile)
                self.assertNotEqual("exact", denied.status)

        owners = {
            "spell.draw_discard_x.spirit_flyers_per_card_type", "zone.discard.whole_hand_result",
            "quantity_expression.declared_effect_amount", "zone.draw.library_to_hand",
            "zone.graveyard.ordered_simultaneous_arrival", "zone.change.destination_replacement",
            "token.creation.fixed_definition", "combat.block.flying",
        }
        self.assertLessEqual(owners, set(program.capability_dependencies))
        source = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())
        for owner in sorted(owners):
            with self.subTest(withdrawn=owner):
                remaining = [cap for cap in program.capability_dependencies if cap != owner]
                closure = self.registry.closure(remaining, profile=profile).to_dict()
                self.assertFalse(strict(replace(program, capability_dependencies=remaining,
                                                capability_closure=closure))["strict"])
                raw = deepcopy(source)
                row = next(row for row in raw["capabilities"] if row["id"] == owner)
                row.update(status="blocked", blockers=["Discard result dependency withheld"])
                registry = build_verified_capability_registry(
                    raw, declaration_source=declarations, discovered_test_ids=discovered,
                )
                denied = registry.closure((owner,), profile=profile)
                self.assertIn(f"status:{owner}:blocked", denied.blockers)
                self.assertNotIn("evidence_index:unverified", denied.blockers)
                binding, _ = register_card(self.db, registry, DISCARD_TYPES_SPELL)
                self.assertFalse(binding["strict_capability_ready"], binding)
                control, _ = register_card(self.db, registry, "Grizzly Bears")
                self.assertTrue(control["strict_capability_ready"], control["blockers"])
        restored, _ = register_card(self.db, self.registry, DISCARD_TYPES_SPELL)
        self.assertTrue(restored["strict_capability_ready"], restored["blockers"])

    def test_actual_windfall_uses_greatest_committed_discard_and_apnap_draw_order(self):
        s = self.session(701090501)
        self.hands(s, {'A': 1, 'B': 3, 'C': 0, 'D': 2})
        source = self.add(s.engine, 'Windfall', zone='hand')
        self.assert_closed(s, source)
        self.prepare(s, mana={'C': 2, 'U': 1})
        originals = {p: tuple(oid for oid in s.state.players[p].zones['hand'] if oid != source.object_id) for p in 'ABCD'}
        self.checkpoint(s)
        # A real old discard cannot inflate this instruction's greatest quantity.
        old = self.add(s.engine, 'Divination', seat='C', zone='hand', ref='private-old-discard')
        from quorune.semantic_runtime.intents import MoveObjectsSimultaneouslyIntent
        from quorune.zone_trigger_events import ZoneTransitionKind
        s.engine.move_objects_simultaneously_intent(MoveObjectsSimultaneouslyIntent(actor='A', object_refs=(old.ref,), expected_zones=('hand',), destination='graveyard', reason='Earlier discard', transition_kind=ZoneTransitionKind.DISCARD))
        self.checkpoint(s)
        self.cast(s, 'A', source)
        seen = []
        from quorune.drawing import transaction
        draw = transaction._record_draw
        def observe(*args, **kwargs):
            self.assertTrue(all(s.state.cards[oid].zone == 'graveyard' for ids in originals.values() for oid in ids))
            seen.append(args[1].resolution.player)
            return draw(*args, **kwargs)
        with patch.object(transaction, '_record_draw', side_effect=observe):self.settle(s)
        self.assertEqual([3] * 4, [len(s.state.players[p].zones['hand']) for p in 'ABCD'])
        self.assertEqual(list('AAABBBCCCDDD'), seen)
        self.private(s)
        self.replay(s, load=True)

    def test_actual_tolarian_winds_counts_current_hand_excluding_spell_and_empty_hand(self):
        for size in (0, 2):
            with self.subTest(size=size):
                s = self.session(701090510 + size)
                self.hands(s, {'A': size})
                source = self.add(s.engine, 'Tolarian Winds', zone='hand')
                scenario.prepare_checkpoint(self, s, source, mana={'C': 1, 'U': 1})
                self.cast(s, 'A', source)
                self.settle(s)
                self.assertEqual(size, len(s.state.players['A'].zones['hand']))
                self.assertEqual('graveyard', s.state.cards[source.object_id].zone)
                self.private(s)
                self.replay(s, load=True)

    def test_actual_windfall_redirected_discard_pending_privacy_rollback_and_replay(self):
        s = self.session(701090520)
        self.hands(s, {'B': 2})
        self.add(s.engine, 'Dauthi Voidwalker', ref='first-discard-redirect')
        self.add(s.engine, 'Dauthi Voidwalker', ref='second-discard-redirect')
        source = self.add(s.engine, 'Windfall', zone='hand')
        scenario.prepare_checkpoint(self, s, source, mana={'C': 2, 'U': 1})
        self.cast(s, 'A', source)
        self.assertEqual('replacement.order', self.resolve(s).kind)
        self.assertEqual([0, 2, 0, 0], [len(s.state.players[p].zones['hand']) for p in 'ABCD'])
        self.assertNotIn('private-B-0', str(s.packet('pilot:C', full=True)))
        s = self.replay(s, load=True)
        while s.state.pending_decision.kind == 'replacement.order':
            principal = s.pending_principals()[0]
            packet = s.packet(principal, full=True)['decision']['ctx']
            command = {'action_id': 'choose', 'replacement': packet['options'][0]['id']}
            before = authoritative_state_hash(s.state)
            self.assertFalse(s.act('pilot:D', command).ok)
            self.assertEqual(before, authoritative_state_hash(s.state))
            accepted = scenario.accepted_action(self, s.act, principal, command)
        self.settle(s)
        self.assertEqual([2] * 4, [len(s.state.players[p].zones['hand']) for p in 'ABCD'])
        self.assertTrue(all(next(c for c in s.state.cards.values() if c.ref == f'private-B-{index}').zone == 'exile' for index in range(2)))
        self.private(s)
        self.replay(s, load=True)

    def test_actual_whispering_madness_draws_before_encoding_and_repeats_combat_copy(self):
        s = self.session(701090530)
        self.hands(s, {'A': 1, 'B': 2})
        source = self.add(s.engine, 'Whispering Madness', zone='hand')
        creature = self.add(s.engine, 'Grizzly Bears')
        creature.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, s, source, mana={'C': 2, 'U': 1, 'B': 1})
        self.cast(s, 'A', source)
        self.assertEqual('semantic.choice', self.resolve(s).kind)
        self.assertEqual([2] * 4, [len(s.state.players[p].zones['hand']) for p in 'ABCD'])
        self.choose_as(s, 'A', cards=[creature.ref])
        self.settle(s)
        self.attack(s, [(creature, 'B')])
        self.until(s, lambda s: any(str(item.semantic_key).startswith('builtin:cipher:') for item in s.state.stack))
        self.assertEqual('selection.exile_cast', self.resolve(s).kind)
        s = self.replay(s, load=True)
        self.choose_as(s, 'A', choice='cast')
        self.settle(s)
        self.assertEqual([2] * 4, [len(s.state.players[p].zones['hand']) for p in 'ABCD'])
        self.assertEqual('exile', s.state.cards[source.object_id].zone)
        self.private(s)
        self.replay(s, load=True)

    def test_actual_retrace_and_flashback_keep_casting_discards_out_of_resolution_count(self):
        for index, (name, option, mana) in enumerate((('Decaying Time Loop', 'retrace', {'C': 3, 'R': 1}),
                                                    ('Shattered Perception', 'flashback', {'C': 5, 'R': 1}))):
            with self.subTest(card=name):
                s = self.session(701090540 + index)
                self.hands(s, {'A': 2})
                source = self.add(s.engine, name, zone='graveyard')
                land = self.add(s.engine, 'Island', zone='hand', ref='private-retrace-price') if option == 'retrace' else None
                scenario.prepare_checkpoint(self, s, source, mana=mana)
                offered = next(a for a in s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if a.get('card') == source.ref and a['id'].startswith('cast:'))
                command = {'action_id': offered['id'], 'cost_option': option, 'pay': 'auto'}
                if land is not None:command['discard_cards'] = [land.ref]
                before = authoritative_state_hash(s.state)
                self.assertFalse(s.act('pilot:D', command).ok)
                self.assertEqual(before, authoritative_state_hash(s.state))
                accepted = scenario.accepted_action(self, s.act, 'pilot:A', command)
                if land is not None:self.assertEqual('graveyard', s.state.cards[land.object_id].zone)
                s = self.replay(s, load=True)
                self.settle(s)
                self.assertEqual(2, len(s.state.players['A'].zones['hand']))
                self.assertEqual('graveyard' if option == 'retrace' else 'exile', s.state.cards[source.object_id].zone)
                self.private(s)
                self.replay(s, load=True)

    def test_actual_soratami_return_cost_and_archivist_tap_cost_precede_discard_counts(self):
        for index, name in enumerate(('Soratami Seer', "Jace's Archivist")):
            with self.subTest(card=name):
                s = self.session(701090550 + index)
                self.hands(s, {'A': 1, 'B': 2})
                source = self.add(s.engine, name)
                source.acquired_control_turn_count = -1
                lands = [self.add(s.engine, 'Island', ref='returned-land-' + str(i)) for i in range(2)] if index == 0 else []
                self.assert_closed(s, source)
                self.prepare(s, mana={'C': 4} if index == 0 else {'U': 1})
                self.checkpoint(s)
                offered = next(a for a in s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if a['id'].startswith('activate:' + source.ref + ':'))
                command = {'action_id': offered['id'], 'pay': 'auto'}
                if lands:
                    command['cost_cards'] = [c.ref for c in lands]
                    bad = {**command, 'cost_cards': [lands[0].ref, lands[0].ref]}
                    before = authoritative_state_hash(s.state)
                    self.assertFalse(s.act('pilot:A', bad).ok)
                    self.assertEqual(before, authoritative_state_hash(s.state))
                accepted = scenario.accepted_action(self, s.act, 'pilot:A', command)
                if lands:self.assertTrue(all(s.state.cards[c.object_id].zone == 'hand' for c in lands))
                else:self.assertTrue(s.state.cards[source.object_id].tapped)
                self.settle(s)
                self.assertEqual([3, 2, 0, 0] if lands else [2] * 4, [len(s.state.players[p].zones['hand']) for p in 'ABCD'])
                if lands:self.assertTrue(all(s.state.cards[c.object_id].zone == 'graveyard' for c in lands))
                self.private(s)
                self.replay(s, load=True)

    def test_actual_incendiary_command_orders_damage_then_each_players_own_discard_draw(self):
        s = self.session(701090560)
        self.hands(s, {'A': 1, 'B': 3, 'C': 0, 'D': 2})
        source = self.add(s.engine, 'Incendiary Command', zone='hand')
        scenario.prepare_checkpoint(self, s, source, mana={'C': 3, 'R': 2})
        offered = next(a for a in s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if a.get('card') == source.ref and a['id'].startswith('cast:'))
        accepted = s.act('pilot:A', {'action_id': offered['id'], 'modes': ['mode_4', 'mode_1'], 'targets': ['B'], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.settle(s)
        self.assertEqual(36, s.state.players['B'].life)
        self.assertEqual([1, 3, 0, 2], [len(s.state.players[p].zones['hand']) for p in 'ABCD'])
        self.private(s)
        self.replay(s, load=True)

    def test_actual_incendiary_nonbasic_target_gates_the_untargeted_discard_mode(self):
        # CR 608.2b: losing every selected target prevents both chosen modes.
        for departed in (False, True):
            with self.subTest(departed=departed):
                s = self.session(701090561 + int(departed))
                self.hands(s, {'A': 1, 'B': 3, 'C': 0, 'D': 2})
                source = self.add(s.engine, 'Incendiary Command', zone='hand')
                land = self.add(s.engine, 'Tree of Tales', seat='B')
                basic = self.add(s.engine, 'Island', seat='C')
                scenario.prepare_checkpoint(self, s, source, mana={'C': 3, 'R': 2})
                offered = next(a for a in s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                    if a.get('card') == source.ref and a['id'].startswith('cast:'))
                command = {'action_id': offered['id'], 'modes': ['mode_3', 'mode_4'],
                    'targets': [land.ref], 'pay': 'auto'}
                before = authoritative_state_hash(s.state)
                self.assertFalse(s.act('pilot:D', command).ok)
                self.assertEqual(before, authoritative_state_hash(s.state))
                self.assertFalse(s.act('pilot:A', {**command, 'targets': [basic.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(s.state))
                accepted = scenario.accepted_action(self, s.act, 'pilot:A', command)
                original = {seat: tuple(s.state.players[seat].zones['hand']) for seat in 'ABCD'}
                s = self.replay(s, load=True)
                if departed:
                    self.priority(s, 'B')
                    accepted = s.act('pilot:B', {'action_id': 'concede', 'choices': {'confirm_concede': True}})
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.assertNotEqual('battlefield', s.state.cards[land.object_id].zone)
                self.settle(s)
                self.assertEqual('graveyard', s.state.cards[source.object_id].zone)
                if departed:
                    self.assertEqual({seat: original[seat] for seat in 'ACD'},
                        {seat: tuple(s.state.players[seat].zones['hand']) for seat in 'ACD'})
                else:
                    self.assertEqual('graveyard', s.state.cards[land.object_id].zone)
                    self.assertEqual([1, 3, 0, 2], [len(s.state.players[seat].zones['hand']) for seat in 'ABCD'])
                    self.assertTrue(all(s.state.cards[oid].zone == 'graveyard'
                        for cards in original.values() for oid in cards))
                self.assertEqual('battlefield', s.state.cards[basic.object_id].zone)
                self.private(s)
                self.replay(s, load=True)
