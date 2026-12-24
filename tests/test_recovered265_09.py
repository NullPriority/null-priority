"""CR 400–408 cross-zone controls using the November 2026 rule pin."""

from __future__ import annotations

import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import find_fixture_card, load_assets, make_rules_fixture_session
from quorune.engine import CommanderEngine, GameRuleError, TURN_STEPS
from quorune.model import GameConfig, GameState, StackItem
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.private_opponent_top_exile import grant_private_library_search_play
from quorune.session import CommanderSession
from quorune.targets import TargetGroup
from quorune.zone_object_state import face_down_exile_viewers
import test_stack_rules as stack
import test_exile_rules as exile
from native_database_fixture import native_database_teardown


class ZoneBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def game(self, seed: int, players: int = 4) -> CommanderSession:
        return make_rules_fixture_session(
            self.db, self.mishra, self.zimone, players=players, seed=seed,
        )

    # Both existing stage helpers expect a database and a fixture-card lookup.
    card = staticmethod(find_fixture_card)

    def stage(self, engine, owner, name, *, ref):
        return stack.StackRuleTests.put_spell_on_stack(self, engine, owner, name, ref=ref)

    def verify_replay(self, game, count):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "zone-boundary"
            game.save(path)
            result = replay_record(path, self.db, verify=True)
            self.assertTrue(result["ok"], result)
            self.assertEqual(count, result["commands"])

    def test_initial_deck_partition_precedes_every_opening_draw(self):
        draw = CommanderEngine.draw
        for seats in ("AB", "ABCD"):
            decks = {seat: (self.mishra, self.zimone)[i % 2] for i, seat in enumerate(seats)}
            calls = []
            original = {}

            def inspect(engine, seat, count=1, **kwargs):
                if not calls:
                    for owner, deck in decks.items():
                        zones = engine.state.players[owner].zones
                        self.assertFalse(zones["battlefield"])
                        self.assertFalse(zones["hand"])
                        self.assertNotIn("ante", zones)
                        self.assertEqual(
                            sorted(deck.commanders),
                            sorted(engine.state.cards[key].printed_name for key in zones["command"]),
                        )
                        library = list(zones["library"])
                        self.assertEqual(
                            sorted(self.db.lookup(entry.name).name for entry in deck.entries
                                   if entry.board == "mainboard" for _ in range(entry.quantity)),
                            sorted(engine.state.cards[key].printed_name for key in library),
                        )
                        self.assertTrue(all(engine.state.cards[key].owner == owner for key in library))
                        self.assertTrue(set(library).isdisjoint(zones["command"]))
                        original[owner] = library
                calls.append(seat)
                return draw(engine, seat, count, **kwargs)

            with patch.object(CommanderEngine, "draw", inspect):
                state = CommanderEngine.create(
                    self.db, decks, first_player="B", config=GameConfig(seed=40101),
                ).state
            self.assertEqual(list(seats[1:] + seats[:1]), calls)
            for owner in seats:
                zones = state.players[owner].zones
                self.assertEqual(original[owner][:-7], zones["library"])
                self.assertCountEqual(original[owner][-7:], zones["hand"])
                self.assertFalse(zones["battlefield"])

    def test_spell_and_ability_target_facts_are_distinct(self):
        engine = self.game(40504).engine
        spell = self.stage(engine, "B", "Elves of Deep Shadow", ref="S-elf")
        card = engine.state.cards[spell.card_object_id]
        source = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        for kind in ("activated_ability", "triggered_ability"):
            item = StackItem(
                stack_id=engine._stable_runtime_id("stack", kind), ref="S-" + kind,
                kind=kind, controller="A", label="Source ability",
                source_object_id=source.object_id, visibility=list(engine.seats),
            )
            engine.state.stack.append(item)
        engine.change_control(source.object_id, "C", reason="source changed after stacking")
        self.assertEqual("C", source.controller)
        group = TargetGroup.from_mapping({
            "zones": ["stack"], "categories": ["spell", "ability"], "count": 1,
        })
        rows = {row["ref"]: row for row in engine._target_candidate_rows("D", group)}
        self.assertEqual({item.ref for item in engine.state.stack}, set(rows))
        self.assertIs(card, rows[spell.ref]["card"])
        self.assertEqual("spell", rows[spell.ref]["category"])
        self.assertEqual("B", rows[spell.ref]["controller"])
        self.assertEqual(self.db.lookup(card.printed_name).type_line,
                         engine._target_snapshot(spell.ref)["type_line"])
        for item in engine.state.stack[1:]:
            row = rows[item.ref]
            self.assertEqual("ability", row["category"])
            self.assertEqual("A", row["controller"])
            self.assertIsNone(row["card"])
            self.assertEqual("", engine._target_snapshot(item.ref)["type_line"])

    def test_departure_does_not_resolve_the_surviving_spell(self):
        game = self.game(40568)
        engine = game.engine
        state = engine.state
        lower = self.stage(engine, "A", "Sol Ring", ref="S-survive")
        top = self.stage(engine, "B", "Elves of Deep Shadow", ref="S-depart")
        state.priority_player = "B"
        engine.pump()
        game.initial_checkpoint = checkpoint_envelope(state)
        before = authoritative_state_hash(state)
        denied = game.act("pilot:B", {"action_id": "concede", "choices": {"confirm_concede": False}})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual([lower, top], game.state.stack)
        result = game.act("pilot:B", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(result.ok, result.summary)
        state = game.state
        self.assertEqual({"A", "C", "D"}, set(game.engine.active_seats))
        self.assertEqual("outside", state.cards[top.card_object_id].zone)
        self.assertEqual([lower], state.stack)
        self.assertNotIn("B", state.priority_passes)
        self.assertEqual("stack", state.cards[lower.card_object_id].zone)
        self.assertFalse(state.game_over)
        passed = []
        for _ in range(3):
            actor = state.priority_player
            self.assertNotIn(actor, passed)
            self.assertIn(actor, game.engine.active_seats)
            passed.append(actor)
            self.assertEqual([lower], state.stack)
            result = scenario.accepted_action(self, game.act, "pilot:" + actor, {"a": "pass"})
        self.assertCountEqual("ACD", passed)
        self.assertFalse(state.stack)
        self.assertEqual("battlefield", state.cards[lower.card_object_id].zone)
        self.verify_replay(game, 4)

    def test_face_down_look_does_not_restore_characteristics(self):
        game = self.game(40603)
        engine = game.engine
        hidden = find_fixture_card(engine, "B", "Elves of Deep Shadow")
        public = find_fixture_card(engine, "B", "Birds of Paradise")
        for card in (hidden, public):
            engine.move_card(card.object_id, "exile", log=False)
        hidden.face_down = True
        hidden.known_to = ["C"]
        hidden.revealed_to = []
        all_cards = {"zones": ["exile"], "categories": ["card"], "count": 1}
        generic = TargetGroup.from_mapping(all_cards)
        creatures = TargetGroup.from_mapping({**all_cards, "creature": True})
        # CR 406.3a applies independently of whether the viewer can look.
        for viewer in engine.seats:
            with self.subTest(viewer=viewer):
                packet = game.packet("pilot:" + viewer, full=True)
                views = {item["id"]: item for item in packet["state"]["players"]["B"]["ex"]}
                self.assertEqual(public.printed_name, views[public.ref]["n"])
                self.assertEqual(hidden.printed_name if viewer == "C" else "?", views[hidden.ref]["n"])
                if viewer == "C":
                    self.assertIs(hidden, engine._resolve_object(viewer, hidden.printed_name, zones={"exile"}))
                else:
                    self.assertNotIn("cid", views[hidden.ref])
                    with self.assertRaisesRegex(GameRuleError, "Could not find"):
                        engine._resolve_object(viewer, hidden.printed_name, zones={"exile"})
                self.assertIn(hidden.ref, engine._target_candidates(viewer, generic))
                self.assertNotIn(hidden.ref, engine._target_candidates(viewer, creatures))
                self.assertIn(public.ref, engine._target_candidates(viewer, creatures))
                row = next(row for row in engine._target_candidate_rows(viewer, generic)
                           if row["ref"] == hidden.ref)
                self.assertIsNone(row["power"])
                self.assertIsNone(row["toughness"])
        hidden.annotations["continuous_power"] = 5
        annotated = next(row for row in engine._target_candidate_rows("C", generic)
                         if row["ref"] == hidden.ref)
        self.assertIsNone(annotated["power"])
        hidden.annotations.pop("continuous_power")
        snapshot = engine._target_snapshot(hidden.ref)
        self.assertEqual(("", [], 0), (snapshot["type_line"], snapshot["colors"], snapshot["mana_value"]))
        self.assertTrue(engine._target_identity_matches_snapshot(hidden.ref, snapshot))
        engine.move_card(hidden.object_id, "exile", log=False)
        self.assertFalse(engine._target_identity_matches_snapshot(hidden.ref, snapshot))
        self.assertIn(hidden.ref, engine._target_candidates("C", creatures))
        self.assertEqual(self.db.lookup(hidden.printed_name).type_line, engine._target_snapshot(hidden.ref)["type_line"])

    def test_private_play_grants_follow_independent_incarnations(self):
        game = self.game(40605)
        engine = game.engine
        first = find_fixture_card(engine, "A", "Sol Ring")
        second = find_fixture_card(engine, "A", "Lightning Greaves")
        for card in (first, second):
            engine.move_card(card.object_id, "exile", log=False)
            card.face_down = True
            card.known_to = ["A"]
            card.revealed_to = []
            self.assertEqual({"A"}, face_down_exile_viewers(engine.state, card))
            self.assertIsNone(engine._temporary_play_permission("A", card))
            grant_private_library_search_play(card, viewer="A")
        import json

        restored = GameState.from_dict(json.loads(json.dumps(game.state.to_dict())))
        recovered = CommanderEngine(self.db, restored, engine.semantics)
        for host in (engine, recovered):
            current, other = (host.state.cards[card.object_id] for card in (first, second))
            for card in (current, other):
                self.assertTrue(host._temporary_play_permission("A", card)["allow_spell"])
                self.assertIsNone(host._temporary_play_permission("B", card))
            old_identity = current.logical_object_id
            other_identity = other.logical_object_id
            host.move_card(current.object_id, "exile", log=False)
            self.assertNotEqual(old_identity, current.logical_object_id)
            self.assertIsNone(host._temporary_play_permission("A", current))
            self.assertEqual(other_identity, other.logical_object_id)
            self.assertEqual({"A"}, face_down_exile_viewers(host.state, other))
            self.assertTrue(host._temporary_play_permission("A", other)["allow_spell"])
            # A malformed viewer list cannot expand a private grant.
            other.known_to = ["A", "B"]
            self.assertFalse(face_down_exile_viewers(host.state, other))
            self.assertIsNone(host._temporary_play_permission("B", other))
            self.assertIsNone(host._temporary_play_permission("A", other))
            other.known_to = ["A"]
            self.assertTrue(host._temporary_play_permission("A", other)["allow_spell"])
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(restored))

    def test_land_and_mana_are_immediate_but_a_spell_waits(self):
        for players in (2, 4):
            engine = self.game(40563, players).engine
            state = engine.state
            state.active_player = "A"
            state.phase, state.step = "precombat_main", "main"
            state.phase_index = TURN_STEPS.index((state.phase, state.step))
            engine._grant_priority("A")
            island = find_fixture_card(engine, "A", "Island")
            ring = find_fixture_card(engine, "A", "Sol Ring")
            for card in (island, ring):
                engine.move_card(card.object_id, "hand", log=False)
            origin = island.logical_object_id
            before = authoritative_state_hash(state)
            with self.assertRaises(GameRuleError):
                engine._play_land("B", {"card": island.ref})
            self.assertEqual(before, authoritative_state_hash(state))
            engine._play_land("A", {"card": island.ref})
            self.assertEqual("battlefield", island.zone)
            self.assertNotEqual(origin, island.logical_object_id)
            self.assertFalse(state.stack)
            self.assertEqual("A", state.priority_player)
            engine._activate_mana_plan("A", [{"source": island.ref, "bundle": {"U": 1}}])
            self.assertTrue(island.tapped)
            self.assertEqual(1, state.players["A"].mana_pool["U"])
            self.assertEqual("A", state.priority_player)
            self.assertFalse(state.stack)
            engine._cast("A", {"card": ring.ref, "pay": "manual", "payment": {"U": 1}})
            spell, = state.stack
            self.assertEqual((ring.object_id, "A"), (spell.card_object_id, spell.controller))
            self.assertEqual("stack", ring.zone)
            self.assertTrue(island.tapped)
            self.assertEqual(0, state.players["A"].mana_pool.get("U", 0))
            self.assertEqual("A", state.priority_player)

    def test_empty_round_expires_mana_without_using_the_stack(self):
        game = self.game(40565)
        engine = game.engine
        state = engine.state
        state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        engine._enter_step()
        state.players["A"].mana_pool["U"] = 1
        state.players["C"].mana_pool["G"] = 2
        engine.pump()
        game.initial_checkpoint = checkpoint_envelope(state)
        for actor in "ABCD":
            self.assertEqual("precombat_main", state.phase)
            self.assertEqual(1, state.players["A"].mana_pool["U"])
            self.assertEqual(2, state.players["C"].mana_pool["G"])
            self.assertFalse(state.stack)
            self.assertEqual(actor, state.priority_player)
            result = scenario.accepted_action(self, game.act, "pilot:" + actor, {"a": "pass"})
        self.assertEqual(("combat", "beginning_combat"), (state.phase, state.step))
        self.assertFalse(state.stack)
        self.assertFalse(any(any(p.mana_pool.values()) for p in state.players.values()))
        self.assertEqual("A", state.priority_player)
        self.verify_replay(game, 4)

    def test_control_transfer_keeps_identity_but_return_does_not(self):
        game = self.game(40304)
        engine = game.engine
        card = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        card.tapped = True
        snapshot = engine._target_snapshot(card.ref)
        former = card.logical_object_id
        engine.change_control(card.object_id, "C", reason="transfer before leaving")
        self.assertEqual(former, card.logical_object_id)
        self.assertTrue(engine._target_identity_matches_snapshot(card.ref, snapshot))
        self.assertTrue(card.tapped)
        self.assertEqual("A", card.owner)
        self.assertEqual("C", card.controller)
        engine.move_card(card.object_id, "graveyard", log=False)
        self.assertIn(card.object_id, game.state.players["A"].zones["graveyard"])
        self.assertFalse(engine._target_identity_matches_snapshot(card.ref, snapshot))
        engine.move_card(card.object_id, "battlefield", controller="C", log=False)
        self.assertNotEqual(former, card.logical_object_id)
        self.assertFalse(card.tapped)
        self.assertFalse(engine._target_identity_matches_snapshot(card.ref, snapshot))
        self.assertEqual("C", card.controller)
        self.assertTrue(engine._target_identity_matches_snapshot(card.ref, engine._target_snapshot(card.ref)))

    def test_same_graveyard_preserves_order_while_authorized_reorder_is_private(self):
        game = self.game(40005)
        engine = game.engine
        zones = game.state.players["A"].zones
        ring = find_fixture_card(engine, "A", "Sol Ring")
        boots = find_fixture_card(engine, "A", "Lightning Greaves")
        for card in (ring, boots):
            engine.move_card(card.object_id, "graveyard", log=False)
        expected = [ring.object_id, boots.object_id]
        self.assertEqual(expected, zones["graveyard"])
        identity = ring.logical_object_id
        engine.move_card(ring.object_id, "graveyard", log=False)
        self.assertEqual(expected, zones["graveyard"])
        self.assertEqual(identity, ring.logical_object_id)
        before = list(zones["library"])
        refs = engine.apply_effect(
            {"op": "look_top", "player": "A", "viewer": "A", "count": 3}, actor="A",
        )
        request = {"op": "reorder_top", "player": "A", "viewer": "A"}
        with self.assertRaisesRegex(GameRuleError, "cannot be reordered twice"):
            engine.apply_effect({**request, "cards": [refs[0], refs[0]]}, actor="A")
        self.assertEqual(before, zones["library"])
        engine.apply_effect({**request, "cards": list(reversed(refs))}, actor="A")
        self.assertEqual(before[:-3] + list(reversed(before[-3:])), zones["library"])
        self.assertEqual(expected, zones["graveyard"])
        self.assertEqual(identity, ring.logical_object_id)
        for opponent in "BCD":
            view = game.packet("pilot:" + opponent, full=True)["state"]["players"]["A"]
            self.assertNotIn("known_top", view)
            self.assertEqual(len(before), view["lib_n"])

    def test_unsupported_ante_preserves_each_origin_and_owner(self):
        for players in (2, 4):
            game = self.game(40704, players)
            engine = game.engine
            for seat in engine.seats:
                card = find_fixture_card(engine, seat, "Island")
                engine.move_card(card.object_id, "library", log=False)
                for zone in ("library", "hand", "graveyard", "exile", "battlefield"):
                    if zone == "battlefield":
                        controller = "B" if seat == "A" else "A"
                        engine.move_card(card.object_id, zone, controller=controller, log=False)
                        self.assertNotEqual(controller, card.owner)
                    elif zone != "library":
                        engine.move_card(card.object_id, zone, log=False)
                    with self.subTest(players=players, seat=seat, zone=zone):
                        self.assertEqual(zone, card.zone)
                        before = authoritative_state_hash(game.state)
                        with self.assertRaisesRegex(GameRuleError, "Unsupported destination ante"):
                            engine.move_card(card.object_id, "ante")
                        self.assertEqual(before, authoritative_state_hash(game.state))
                        self.assertEqual((zone, seat), (card.zone, card.owner))
                        self.assertNotIn("ante", game.state.players[seat].zones)

    def test_variant_rejection_precedes_opening_information(self):
        for seats in ("AB", "ABCD"):
            decks = {seat: (self.mishra, self.zimone)[i % 2] for i, seat in enumerate(seats)}
            for profile in ("ante", "planechase", "vanguard", "archenemy", "conspiracy_draft"):
                with self.subTest(seats=seats, profile=profile), patch.object(CommanderEngine, "draw") as draw:
                    with self.assertRaisesRegex(ValueError, "Unsupported Commander format profile"):
                        CommanderSession.create(
                            self.db, decks, first_player="A", config=GameConfig(profile=profile, seed=40803),
                        )
                    draw.assert_not_called()

    def test_ante_legality_is_checked_on_each_board_independently(self):
        from dataclasses import replace
        from quorune.deck import DeckEntry, DeckLoader
        from test_ante_rules import _CardLookup, _record

        commander = _record(
            "Designated", type_line="Legendary Creature — Wizard", commander_legality="legal",
        )
        land = _record("Swamp", type_line="Basic Land — Swamp", commander_legality="legal")
        ante = _record("Contract from Below", type_line="Sorcery", commander_legality="banned")
        ordinary = _record("Ordinary", type_line="Sorcery", commander_legality="legal")
        loader = DeckLoader(_CardLookup([commander, land, ante, ordinary]))
        for board in ("mainboard", "sideboard"):
            for card in (ordinary, ante):
                with self.subTest(board=board, card=card.name):
                    deck = replace(
                        self.mishra, commanders=[commander.name],
                        entries=[DeckEntry(commander.name, 1, "commander"),
                                 DeckEntry(land.name, 98 if board == "mainboard" else 99),
                                 DeckEntry(card.name, 1, board)],
                    )
                    issues = loader.validate_commander_deck(deck)
                    self.assertEqual(
                        [f"Commander legality: {ante.name} is banned on the {board}"] if card is ante else [],
                        [issue for issue in issues if issue.startswith("Commander legality:")],
                    )
                    self.assertEqual(board == "sideboard", "Commander decks cannot use a sideboard" in issues)

    def test_explicit_viewer_overrides_memory_for_lookup_and_projection(self):
        from quorune.private_opponent_library_cast_model import private_opponent_library_cast_permission

        game = self.game(40613)
        engine = game.engine
        card = find_fixture_card(engine, "B", "Elves of Deep Shadow")
        engine.move_card(card.object_id, "exile", log=False)
        card.face_down = True
        card.known_to = ["B", "D"]
        card.revealed_to = []
        card.annotations["temporary_play_permission"] = private_opponent_library_cast_permission(
            card, actor="A", source_stack_ref="S-look",
        )
        state = game.state
        state.priority_player = "A"
        engine.pump()
        game.initial_checkpoint = checkpoint_envelope(state)

        def check(authorized):
            engine = game.engine
            current = game.state.cards[card.object_id]
            self.assertTrue(current.face_down)
            self.assertEqual(authorized, face_down_exile_viewers(game.state, current))
            before = authoritative_state_hash(game.state)
            for seat in engine.active_seats:
                view = game.packet("pilot:" + seat, full=True)["state"]["players"]["B"]["ex"]
                projected, = (row for row in view if row["id"] == current.ref)
                # A public reference selects the object even when the name is private.
                self.assertIs(current, engine._resolve_object(seat, current.ref, zones={"exile"}))
                if seat in authorized:
                    self.assertEqual(current.printed_name, projected["n"])
                    self.assertIs(current, engine._resolve_object(seat, current.printed_name, zones={"exile"}))
                else:
                    self.assertEqual("?", projected["n"])
                    with self.assertRaisesRegex(GameRuleError, "Could not find"):
                        engine._resolve_object(seat, current.printed_name, zones={"exile"})
            self.assertEqual(before, authoritative_state_hash(game.state))

        check({"A"})
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "concede", "confirm_concede": True})
        self.assertNotIn("A", game.engine.active_seats)
        check(set())
        self.verify_replay(game, 1)

    def test_private_top_look_is_not_a_continuous_public_reveal(self):
        # CR 401.6 contrary case only. A private look, interruption and second
        # private look do not cause the continuous-reveal identity transition.
        game = self.game(40106)
        engine = game.engine
        library = game.state.players["A"].zones["library"]
        top = game.state.cards[library[-1]]
        other = game.state.cards[library[-2]]
        identity = top.logical_object_id
        snapshot = engine._target_snapshot(top.ref)
        look = {"op": "look_top", "player": "A", "viewer": "A", "count": 2}
        reorder = {"op": "reorder_top", "player": "A", "viewer": "A"}
        for expected in ([top.ref, other.ref], [other.ref, top.ref]):
            self.assertEqual(expected, engine.apply_effect(look, actor="A"))
            engine.apply_effect({**reorder, "cards": expected[::-1]}, actor="A")
            self.assertEqual(identity, top.logical_object_id)
            self.assertTrue(engine._target_identity_matches_snapshot(top.ref, snapshot))
            self.assertFalse(top.revealed_to)
            self.assertNotIn("known_top", game.packet("pilot:B", full=True)["state"]["players"]["A"])
        self.assertEqual(top.object_id, library[-1])
        self.assertEqual([top.ref, other.ref], engine.apply_effect(look, actor="A"))
        self.assertEqual(identity, top.logical_object_id)
        engine.move_card(top.object_id, "hand", log=False)
        self.assertNotEqual(identity, top.logical_object_id)
        self.assertFalse(engine._target_identity_matches_snapshot(top.ref, snapshot))

    def test_stack_and_exile_fixtures_agree_on_spell_characteristics(self):
        for name, destination in (("Abrade", "graveyard"), ("Sol Ring", "battlefield")):
            expected_record = self.db.lookup(name)
            observations = []
            for stage in (stack.StackRuleTests.put_spell_on_stack, exile.ExileRuleTests.stage_spell):
                engine = self.game(40544, 2).engine
                card = find_fixture_card(engine, "A", name)
                origin = card.zone
                self.assertIn(card.object_id, engine.state.players["A"].zones[origin])
                item = stage(self, engine, "A", name, ref="S-compare")
                self.assertEqual([item], engine.state.stack)
                self.assertNotIn(card.object_id, engine.state.players["A"].zones[origin])
                self.assertEqual(card.object_id, item.card_object_id)
                self.assertEqual("stack", card.zone)
                self.assertEqual(destination, item.default_destination)
                self.assertEqual(list(engine.seats), item.visibility)
                snapshot = engine._target_snapshot(item.ref)
                self.assertEqual(expected_record.type_line, snapshot["type_line"])
                self.assertEqual(expected_record.mana_value, snapshot["mana_value"])
                self.assertEqual("A", snapshot["controller"])
                self.assertEqual("spell", snapshot["category"])
                observations.append((item.kind, item.label, snapshot["type_line"], snapshot["mana_value"]))
            self.assertEqual(observations[0], observations[1])
