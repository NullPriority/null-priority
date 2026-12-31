"""Owner-scoped practice seeds and the ordinary scripted-seat command path."""

from __future__ import annotations

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from common import ROOT
from quorune import CardDatabase, CommanderSession, GameConfig, GameManager, GameService, deck_list_fingerprint
from quorune.deck import DeckDefinition, DeckEntry
from quorune.protocol import PROTOCOL_VERSION
from quorune.record import replay_record
from quorune.service import CommandEnvelope
from scripts.build_test_database import build_fixture_database
from server.app import ProjectionHub, ServerSettings, create_app
from server.community_games import pending_profile_outcomes, profile_game_history, public_game_rows, save_profile_outcomes
from server.guided_practice import (
    DUEL, TABLE, SEED, guided_decision, lesson_action_allowed, lesson_assignment, lesson_priority_holds, lesson_step,
    opponent_decks, student_deck,
)
from server.practice import (
    PracticeScript, create_practice_room, hold_practice_decision, initialize_practice,
    practice_game_view, practice_library, practice_opponent_deck, practice_script_for_game,
    lesson_setup, practice_setup, save_practice_setup,
)
from server.practice_seat import _boundary, _lesson_action, _script_action, run_practice_seat
from server.practice_routes import register_practice_routes
from server.lesson_positions import RECIPES, position
from server.lesson_checkpoints import _load, save_checkpoint
from server.lesson_opponent import academy_action
from server.profile_metrics import ProfileMetrics
from server.request_auth import PrivateResponseHeaders
from server.room_presence import _public_rooms
from server.store import ServerStore, StoreNotFound, utc_now


def fixture_deck():
    return DeckDefinition(
        "Checked fixture deck",
        [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 99)],
        ["Generic Bound Commander"],
    )


def offered(kind, action, context=None, *, seat="B", principal="pilot:B", revision=3):
    return {
        "principal": principal, "view_revision": revision,
        "decision": {"actor": seat, "kind": kind, "id": "actual-boundary", "cap": "opaque",
                     "ctx": context or {}, "allow": [action], "legal_actions": [{"id": action, "action": action}]},
    }


class GuidedTurnTests(unittest.TestCase):
    def test_keyword_trample_suggestion_keeps_the_original_offer(self):
        from server.lesson_positions import suggest_trample
        sources = {"angel": {"power": 4, "targets": ["B"]}, "goblin": {"power": 1, "targets": ["B"]},
                   "bear": {"power": 5, "targets": ["blocker", "B"]}}
        field = {"control": "damage_assignments"}
        offer = {"action": "assign_damage", "form": {"fields": [field]}}
        decision = {"ctx": {"combat": {"damage_sources": sources}}, "legal_actions": [offer]}
        new = suggest_trample(decision)
        self.assertTrue(new["legal_actions"][0]["form"]["fields"][0]["fixed_damage"])
        split = new["legal_actions"][0]["form"]["fields"][0]["default"]
        self.assertEqual({"blocker": 2, "B": 3}, {r["target"]: r["amount"] for r in split if r["source"] == "bear"})
        self.assertNotIn("default", field)
        sources["bear"]["power"] = 4
        self.assertIs(decision, suggest_trample(decision))

    def setUp(self):
        self.records = {}
        self.db = SimpleNamespace(by_oracle_id=self.records.__getitem__)
        self.student = SimpleNamespace(turns_begun=2, mana_pool={}, land_plays_remaining=0)
        self.state = SimpleNamespace(
            players={"A": self.student}, active_player="A", cards={}, pending_decision=None,
            phase="precombat_main", step="precombat_main", stack=[],
        )
        self.add("elves", "Llanowar Elves")
        self.add("bear", "Runeclaw Bear")
        self.add("guard", "Goreclaw, Terror of Qal Sisma")
        self.add("piker", "Goblin Piker", seat="B")

    def add(self, ref, name, seat="A", zone="battlefield"):
        self.records[ref] = SimpleNamespace(
            type_line="Basic Land — Forest" if name == "Forest" else "Creature",
            mana_cost={"elves": "{G}", "bear": "{1}{G}", "piker": "{1}{R}"}.get(ref, ""),
        )
        self.state.cards[ref] = SimpleNamespace(ref=ref, owner=seat, controller=seat, zone=zone,
                                               is_token=False, is_commander=ref == "guard", oracle_id=ref,
                                               printed_name=name, tapped=False)

    def test_fast_priority_stops_for_teaching_but_releases_after_the_block(self):
        self.student.turns_begun = 0
        first = lesson_priority_holds(self.state)
        for step in ("upkeep", "draw"):
            self.state.phase, self.state.step = "beginning", step
            self.assertTrue(first.matches(self.state, "A"))
        self.student.turns_begun = 2
        # Turn two pauses for the narrated draw. Later draws play through.
        self.assertTrue(lesson_priority_holds(self.state).matches(self.state, "A"))
        self.student.turns_begun = 3
        self.assertFalse(lesson_priority_holds(self.state).matches(self.state, "A"))
        self.student.turns_begun = 2
        self.state.phase, self.state.step = "precombat_main", "main"
        self.assertTrue(lesson_priority_holds(self.state).matches(self.state, "A"))
        self.state.active_player = "B"
        self.assertIsNone(lesson_priority_holds(self.state))
        self.student.turns_begun = 3
        self.state.phase, self.state.step = "combat", "declare_blockers"
        after_block = lesson_priority_holds(self.state)
        self.state.step = "combat_damage"
        self.state.combat = SimpleNamespace(first_strike_step=False)
        self.assertTrue(after_block.matches(self.state, "A"))
        self.assertIsNone(lesson_priority_holds(self.state))
        self.student.turns_begun, self.state.active_player = 4, "A"
        self.assertIsNone(lesson_priority_holds(self.state))

    def test_combat_has_a_separate_declaration_and_a_real_legal_pair(self):
        self.add("forest1", "Forest")
        self.add("forest2", "Forest")
        self.assertEqual("combat", lesson_step(self.state, "priority", card_db=self.db))
        self.state.phase, self.state.step = "combat", "beginning_combat"
        self.assertEqual("pass", lesson_step(self.state, "priority", card_db=self.db))
        for turn, active, kind, action, actor, target in (
            (2, "A", "combat.attackers", "attack", "elves", "B"),
            (3, "A", "combat.attackers", "attack", "bear", "B"),
            (3, "B", "combat.blockers", "block", "guard", "piker"),
        ):
            with self.subTest(turn=turn, action=action):
                self.student.turns_begun, self.state.active_player = turn, active
                ctx = {"declaration_constraints": {"domains": {actor: [target, "other"]}}}
                decision = offered(kind, action, ctx, seat="A", principal="pilot:A")["decision"]
                field = {"allow_none": True, "rows": [
                    {"value": actor, "options": [{"value": target}, {"value": "other"}]},
                    {"value": "different", "options": [{"value": target}]},
                ]}
                decision["legal_actions"][0]["form"] = {"fields": [field]}
                result = guided_decision(self.state, decision, card_db=self.db)
                self.assertEqual(action, result["ctx"]["lesson_step"])
                self.assertEqual({actor: target}, lesson_assignment(self.state, action, ctx, card_db=self.db))
                restricted = result["legal_actions"][0]["form"]["fields"][0]
                self.assertFalse(restricted["allow_none"])
                self.assertEqual([{"value": actor, "options": [{"value": target}]}], restricted["rows"])
                self.assertTrue(field["allow_none"])
                self.assertEqual(2, len(field["rows"]))
                ctx["declaration_constraints"]["domains"][actor] = ["other"]
                self.assertIsNone(lesson_assignment(self.state, action, ctx, card_db=self.db))
                self.assertEqual("complete", guided_decision(self.state, decision, card_db=self.db)["ctx"]["lesson_step"])
        self.state.step = "combat_damage"
        self.assertEqual("complete", lesson_step(self.state, "priority", card_db=self.db))

    def test_reconnect_rederives_cast_from_the_current_board_and_legal_actions(self):
        self.add("forest1", "Forest")
        self.add("forest2", "Forest")
        self.state.cards["bear"].zone = "hand"
        decision = offered("priority", "pass", seat="A", principal="pilot:A")["decision"]
        offers = decision["legal_actions"]
        offers.extend([{"id": "cast:bear", "action": "cast", "card": "bear"},
                       {"id": "cast:other", "action": "cast", "card": "other"}])
        self.state.pending_decision = SimpleNamespace(payload_by_actor={"A": {"legal": {"actions": offers}}})
        result = guided_decision(self.state, decision, card_db=self.db)
        self.assertEqual("bear", result["ctx"]["lesson_step"])
        self.assertEqual([offers[1]], result["legal_actions"])
        self.assertFalse(lesson_action_allowed(self.state, "priority", offers[0], card_db=self.db))
        self.assertFalse(lesson_action_allowed(self.state, "priority", offers[2], card_db=self.db))
        # A divergent saved lesson cannot require casting a card the engine no longer offers.
        del offers[1]
        self.assertEqual("complete", guided_decision(self.state, decision, card_db=self.db)["ctx"]["lesson_step"])
        self.assertTrue(lesson_action_allowed(self.state, "priority", offers[0], card_db=self.db))
        only_concede = offered("priority", "concede", seat="A", principal="pilot:A")["decision"]
        self.assertNotIn("lesson_step", guided_decision(self.state, only_concede, card_db=self.db)["ctx"])

    def test_extended_deal_does_not_change_the_opening_or_a_four_player_deck(self):
        import random
        def deal(deck, seat):
            cards = [row.name for row in deck.entries if row.board != "commander" for _ in range(row.quantity)]
            self.assertEqual(len(cards), 99)
            random.Random(f"{SEED}|{seat}|initial").shuffle(cards)
            return cards[::-1]
        duel = deal(student_deck(DUEL), "A")
        table = deal(student_deck(TABLE), "A")
        self.assertEqual(duel[:9], table[:9])
        self.assertEqual("Gigantic Big Bear", duel[9])
        self.assertEqual("Forest", table[9])
        self.assertEqual(["Goblin Piker", "Hulking Bugbear"], deal(opponent_decks(DUEL)[0], "B")[:2])

    def test_turn_four_teaches_the_real_pair_and_trample_assignment(self):
        self.student.turns_begun = 4
        self.add("hasty", "Gigantic Big Bear")
        self.add("defender", "Hulking Bugbear", seat="B")
        self.records["hasty"].mana_cost = "{5}{G}{G}"
        self.records["defender"].mana_cost = "{1}{R}{R}"
        self.state.phase, self.state.step = "combat", "declare_attackers"
        self.assertEqual("attack", lesson_step(self.state, "combat.attackers", card_db=self.db, extended=True))
        ctx = {"declaration_constraints": {"domains": {"guard": ["B"], "hasty": ["B"], "bear": ["B"]}}}
        self.assertEqual({"guard": "B", "hasty": "B"}, lesson_assignment(self.state, "attack", ctx, card_db=self.db))
        self.state.stack = [object()]
        self.assertEqual("trigger", lesson_step(self.state, "priority", card_db=self.db, extended=True))
        self.state.stack = []
        self.assertEqual("bonus", lesson_step(self.state, "priority", card_db=self.db, extended=True))
        self.state.step = "declare_blockers"
        self.assertEqual("trample", lesson_step(self.state, "priority", card_db=self.db, extended=True))
        ctx = {"combat": {"damage_sources": {
            "guard": {"power": 5, "targets": ["defender", "B"]}, "hasty": {"power": 11, "targets": ["B"]},
        }}}
        decision = offered("combat.damage", "assign_damage", ctx, seat="A", principal="pilot:A")["decision"]
        field = {"name": "assignments", "control": "damage_assignments"}
        decision["legal_actions"][0]["form"] = {"fields": [field]}
        result = guided_decision(self.state, decision, card_db=self.db, extended=True)
        self.assertEqual("damage", result["ctx"]["lesson_step"])
        self.assertTrue(result["legal_actions"][0]["form"]["fields"][0]["fixed_damage"])
        assigned = result["legal_actions"][0]["form"]["fields"][0]["default"]
        self.assertEqual([("guard", "defender", 3), ("guard", "B", 2), ("hasty", "B", 11)],
                         [(r["source"], r["target"], r["amount"]) for r in assigned])
        self.assertNotIn("default", field)
        self.state.step = "combat_damage"
        self.assertEqual("complete", lesson_step(self.state, "priority", card_db=self.db, extended=True))

    def test_guided_opponent_waits_for_second_main_and_blocks_only_goreclaw(self):
        packet = offered("priority", "pass")
        packet["decision"]["allow"].append("cast")
        packet["decision"]["legal_actions"].append({
            "action": "cast", "from": "hand", "id": "cast:B03", "card": "B03",
        })
        packet["state"] = {"turn": {"phase": "precombat_main"}, "players": {
            "B": {"hand": [{"id": "B03", "n": "Hulking Bugbear"}]},
        }}
        self.assertEqual(("pass", {}), _lesson_action(packet))
        packet["state"]["turn"]["phase"] = "postcombat_main"
        self.assertEqual(("cast:B03", {}), _lesson_action(packet))
        packet = offered("combat.blockers", "block", {
            "declaration_constraints": {"domains": {"B03": ["A01", "A12"]}, "maximum_requirements": 0,
                                        "restrictions": [], "requirements": []},
        })
        packet["state"] = {"players": {"B": {"bf": [{"id": "B03", "n": "Hulking Bugbear"}]},
                                       "A": {"bf": [{"id": "A01", "n": "Goreclaw, Terror of Qal Sisma"}]}}}
        self.assertEqual(("block", {"blocks": {"B03": "A01"}}), _lesson_action(packet))

    def test_lesson_opponent_can_continue_after_its_preferred_defender_is_eliminated(self):
        packet = offered("combat.attackers", "attack", {
            "defenders": ["A"], "declaration_constraints": {
                "domains": {"merfolk": ["A"]}, "maximum_requirements": 0, "restrictions": [],
            },
        }, seat="D", principal="pilot:D")
        self.assertEqual(("attack", {"attackers": {"merfolk": "A"}}), _lesson_action(packet))


class PracticeStoreTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = ServerStore(Path(temporary.name) / "practice.sqlite3")
        with self.store._connection(write=True) as connection:
            initialize_practice(connection)
        (owner, self.owner_token), (stranger, self.stranger_token) = (
            self.store.create_guest("Same display name") for _ in range(2)
        )
        self.owner, self.stranger = owner["guest_id"], stranger["guest_id"]
        self.deck = fixture_deck()
        self.deck_id = self.store.save_library_deck(self.owner, self.deck, fingerprint=deck_list_fingerprint(self.deck),
                                                   previous_id=None)["id"]

    def new_setup(self):
        return save_practice_setup(self.store, self.owner, name="My opening", deck_id=self.deck_id,
                                   deck=self.deck, catalog_hash="a" * 64, first_player="B")

    def test_owner_exit_is_scoped_to_the_persisted_tutorial_and_seat(self):
        from server.guided_practice import LEGACY_DUEL
        from server.practice import owned_tutorial_status

        for index, recipe in enumerate((DUEL, LEGACY_DUEL, TABLE, next(iter(RECIPES)))):
            with self.subTest(recipe=recipe):
                setup = lesson_setup(self.store, self.owner, recipe, "a" * 64)
                opponents = (position(RECIPES[recipe])[2][1],) if recipe in RECIPES else opponent_decks(recipe)
                room = create_practice_room(self.store, self.owner, setup, opponents[0],
                                            tuple({} for _ in range(1 + len(opponents))), extra=opponents[1:])
                game = f"{900 + index:032x}"
                self.store.commit_started_game(room.room_id, game, "fixture", 7, save_record=lambda: None,
                                               expected_roster=self.store.start_spec(room.room_id, self.owner).roster)
                self.assertEqual("active", owned_tutorial_status(self.store, game, self.owner, self.owner_token))
                self.assertIsNone(owned_tutorial_status(self.store, game, self.stranger, self.stranger_token))
                with self.store._connection(write=True) as db:
                    db.execute("UPDATE room_members SET spectator=1 WHERE room_id=? AND guest_id=?",
                               (room.room_id, self.owner))
                self.assertIsNone(owned_tutorial_status(self.store, game, self.owner, self.owner_token))

    def test_normal_departures_and_completed_lesson_never_call_abort(self):
        from server.app import ServerRuntime
        from unittest.mock import AsyncMock

        runtime = SimpleNamespace(store=self.store, abandon_game=AsyncMock())
        for index, kind in enumerate(("practice", "match", "complete")):
            with self.subTest(kind=kind):
                setup = (lesson_setup(self.store, self.owner, DUEL, "a" * 64)
                         if kind == "complete" else self.new_setup())
                opponent = opponent_decks(DUEL)[0] if kind == "complete" else practice_opponent_deck(setup.opponent_recipe)
                room = create_practice_room(self.store, self.owner, setup, opponent, ({}, {}))
                game = f"{950 + index:032x}"
                self.store.commit_started_game(room.room_id, game, "fixture", 7, save_record=lambda: None,
                                               expected_roster=self.store.start_spec(room.room_id, self.owner).roster)
                if kind == "match":
                    with self.store._connection(write=True) as db:
                        db.execute("DELETE FROM practice_rooms WHERE room_id=?", (room.room_id,))
                if kind == "complete":
                    self.store.update_game_state(game, 7, "complete")
                before = self.store.game_row(game)
                asyncio.run(ServerRuntime.leave_game_room(runtime, game, self.owner, self.owner_token))
                self.assertEqual(before, self.store.game_row(game))
                runtime.abandon_game.assert_not_awaited()
                with self.store._connection() as db:
                    self.assertIsNotNone(db.execute("SELECT 1 FROM game_room_departures WHERE game_id=? AND guest_id=?",
                                                    (game, self.owner)).fetchone())

    def test_advanced_recipes_retain_seed_order_and_credentialless_opponents(self):
        from collections import Counter
        from random import Random

        baseline = None
        for index, (recipe, topic) in enumerate(RECIPES.items()):
            with self.subTest(topic=topic):
                setup = lesson_setup(self.store, self.owner, recipe, "a" * 64)
                seed, first, (student, opponent) = position(topic)
                self.assertEqual(("B" if topic == "response" else "A", seed), (setup.first_player, setup.seed))
                self.assertEqual(student.to_dict(), setup.deck.to_dict())
                for seat, deck in (("A", student), ("B", opponent)):
                    names = [entry.name for entry in deck.entries if entry.board == "mainboard"]
                    self.assertEqual(99, len(names))
                    if baseline is None:
                        baseline = Counter(names)
                    self.assertEqual(baseline, Counter(names))
                    Random(f"{seed}|{seat}|initial").shuffle(names)
                    if seat == "A" and topic == "types":
                        self.assertEqual("Gigantic Big Bear", names[-15])
                    if seat == "A" and topic == "copy":
                        self.assertEqual(["Reverberate", "Lightning Bolt"], names[-14:-12])
                room = create_practice_room(self.store, self.owner, setup, opponent, ({}, {}))
                spec = self.store.start_spec(room.room_id, self.owner)
                gid = format(index + 1, "032x")
                self.store.commit_started_game(room.room_id, gid, "fixture", 7, expected_roster=spec.roster,
                                               save_record=lambda: None)
                self.assertIsNone(practice_script_for_game(self.store, gid, "A"))
                self.assertIsNone(practice_game_view(self.store, gid, self.stranger, 7))
                self.assertEqual(topic, practice_script_for_game(self.store, gid).topic)
                self.assertEqual(topic, practice_game_view(self.store, gid, self.owner, 7)["lesson"])
                self.assertEqual([], self.store.recent_games(self.owner))
                self.assertEqual({"setups": [], "runs": []}, practice_library(self.store, self.owner))

    def test_tutorial_cache_needs_the_same_programs_and_an_intact_state(self):
        from quorune.record_checkpoint import authoritative_state_hash

        path = self.store.path.parent / "tutorial-positions" / "types.json.gz"
        state = {"game_id": "example", "revision": 12}
        snapshot = {"state": state, "state_hash": authoritative_state_hash(state)}
        self.assertIsNone(_load(path, "catalog-a"))
        save_checkpoint(path, "catalog-a", snapshot)
        self.assertEqual(snapshot, _load(path, "catalog-a"))
        self.assertIsNone(_load(path, "catalog-b"))
        state["revision"] = 13
        save_checkpoint(path, "catalog-a", snapshot)
        self.assertIsNone(_load(path, "catalog-a"))
        path.write_bytes(b"truncated")
        self.assertIsNone(_load(path, "catalog-a"))

    def test_guided_rooms_use_distinct_private_seats_and_reuse_the_seed(self):
        for recipe, seats in ((DUEL, "AB"), (TABLE, "ABCD")):
            setup = lesson_setup(self.store, self.owner, recipe, "a" * 64)
            again = lesson_setup(self.store, self.owner, recipe, "a" * 64)
            self.assertEqual((setup.setup_id, SEED), (again.setup_id, again.seed))
            self.assertEqual(student_deck(recipe).to_dict(), again.deck.to_dict())
            self.assertRaises(StoreNotFound, practice_setup, self.store, self.stranger, setup.setup_id)
            enemies = opponent_decks(recipe)
            room = create_practice_room(self.store, self.owner, setup, enemies[0],
                                        tuple({} for _ in seats), extra=enemies[1:])
            spec = self.store.start_spec(room.room_id, self.owner)
            self.assertEqual(list(seats), list(spec.decks))
            self.assertFalse(spec.codex_seats)
            game = ("e" if recipe == DUEL else "f") * 32
            self.store.commit_started_game(room.room_id, game, "fixture", 7,
                                           expected_roster=spec.roster, save_record=lambda: None)
            self.assertIsNone(practice_script_for_game(self.store, game, "A"))
            self.assertIsNone(practice_game_view(self.store, game, self.stranger, 7))
            for seat in "BCD":
                bot = practice_script_for_game(self.store, game, seat)
                if seat not in seats:
                    self.assertIsNone(bot)
                    continue
                self.assertTrue(bot.lesson)
                self.assertEqual(spec.roster[seats.index(seat)][1], bot.opponent_guest_id)
                self.assertTrue(hold_practice_decision(self.store, bot, 7, "choice-" + seat))
            self.assertEqual([], self.store.recent_games(self.owner))
            self.store.update_game_state(game, 8, "complete" if recipe == DUEL else "aborted")
            self.assertEqual([], self.store.recent_games(self.owner))
            self.assertEqual({"setups": [], "runs": []}, practice_library(self.store, self.owner))

    def test_guided_opening_and_opponent_offers_are_narrowed(self):
        self.assertTrue(lesson_action_allowed(None, "mulligan.declare", {"action": "keep"}, card_db=None))
        self.assertFalse(lesson_action_allowed(None, "mulligan.declare", {"action": "mulligan"}, card_db=None))
        packet = offered("priority", "pass")
        packet["decision"]["allow"].append("cast")
        card = {"action": "cast", "from": "hand", "id": "cast:B11",
                "form": {"v": 1, "fields": [], "variants": {"default": "normal", "required": False,
                    "field": "cost_option", "options": [{"value": "normal", "fields": []}]}}}
        packet["decision"]["legal_actions"].append(card)
        self.assertEqual(("cast:B11", {}), _lesson_action(packet))
        self.assertEqual(("pass", {}), _script_action(packet))
        card["form"]["fields"] = [{"name": "targets"}]
        self.assertEqual(("pass", {}), _lesson_action(packet))

    def test_lesson_follows_opening_card_roles_and_releases_priority_after_resolution(self):
        records = {
            "mana": SimpleNamespace(type_line="Basic Land — Forest", mana_cost=""),
            "creature": SimpleNamespace(type_line="Creature — Druid", mana_cost="{G}"),
            "trick": SimpleNamespace(type_line="Instant", mana_cost="{G}"),
            "large": SimpleNamespace(type_line="Creature — Bear", mana_cost="{1}{G}"),
        }
        db = SimpleNamespace(by_oracle_id=records.__getitem__)
        cards = {key: SimpleNamespace(oracle_id=key, ref=key, owner="A", controller="A", is_token=False,
                                      zone="hand") for key in records}
        state = SimpleNamespace(cards=cards, stack=[], turn_sequence=1, active_player="A", pending_decision=None,
                                phase="precombat_main", players={"A": SimpleNamespace(mana_pool={}, turns_begun=1,
                                                                                     land_plays_remaining=1)})

        def allowed(action, **fields):
            return lesson_action_allowed(state, "priority", {"action": action, **fields}, card_db=db)

        self.assertTrue(allowed("play_land"))
        self.assertFalse(allowed("pass"))
        state.players["A"].land_plays_remaining = 0
        cards["mana"].zone = "battlefield"
        self.assertTrue(allowed("activate", mana_ability=True))
        self.assertFalse(allowed("activate", mana_ability=False))
        state.players["A"].mana_pool["G"] = 1
        self.assertTrue(allowed("cast", card="creature"))
        for ref in ("trick", "large", "unknown"):
            with self.subTest(ref=ref):
                self.assertFalse(allowed("cast", card=ref))
        cards["creature"].zone = "battlefield"
        self.assertTrue(allowed("pass"))
        self.assertTrue(allowed("concede"))

    def test_setup_snapshot_survives_library_removal_and_reuses_the_same_seed(self):
        with self.assertRaises(StoreNotFound):
            save_practice_setup(self.store, self.stranger, name="Foreign", deck_id=self.deck_id,
                                deck=self.deck, catalog_hash="a" * 64, first_player="A")
        setup = self.new_setup()
        self.store.delete_saved_deck(self.owner, self.deck_id)
        frozen = practice_setup(self.store, self.owner, setup.setup_id)
        self.assertEqual((setup.seed, "B", self.deck.to_dict()), (frozen.seed, frozen.first_player, frozen.deck.to_dict()))
        with self.assertRaises(StoreNotFound):
            practice_setup(self.store, self.stranger, setup.setup_id)
        self.assertEqual({"setups": [], "runs": []}, practice_library(self.store, self.stranger))
        opponent = practice_opponent_deck(frozen.opponent_recipe)
        rooms = [create_practice_room(self.store, self.owner, frozen, opponent, ({}, {})) for _ in range(2)]
        specs = [self.store.start_spec(room.room_id, self.owner) for room in rooms]
        self.assertNotEqual(rooms[0].room_id, rooms[1].room_id)
        for spec in specs:
            self.assertEqual((frozen.seed, "commander_duel", {}), (spec.seed, spec.profile, spec.codex_seats))
            self.assertEqual(self.deck.to_dict(), spec.decks["A"].to_dict())
            self.assertEqual(opponent.to_dict(), spec.decks["B"].to_dict())

    def test_run_registration_requires_the_exact_credentialless_seat_and_revision(self):
        setup = self.new_setup()
        opponent = practice_opponent_deck(setup.opponent_recipe)
        room = create_practice_room(self.store, self.owner, setup, opponent, ({}, {}))
        spec = self.store.start_spec(room.room_id, self.owner)
        game_id = "c" * 32
        self.store.commit_started_game(room.room_id, game_id, "fixture", 7, expected_roster=spec.roster, save_record=lambda: None)
        binding = practice_script_for_game(self.store, game_id)
        self.assertEqual(("B", spec.roster[1][1]), (binding.seat, binding.opponent_guest_id))
        self.assertEqual(game_id, practice_library(self.store, self.owner)["runs"][0]["game_id"])
        self.assertEqual([game_id], [game["game_id"] for game in self.store.recent_games(self.owner)])
        self.assertFalse(hold_practice_decision(self.store, binding, 6, "stale"))
        self.assertTrue(hold_practice_decision(self.store, binding, 7, "present"))
        self.assertFalse(hold_practice_decision(self.store, binding, 7, "present"))
        self.assertTrue(practice_game_view(self.store, game_id, self.owner, 7)["blocked"])
        self.assertFalse(practice_game_view(self.store, game_id, self.owner, 8)["blocked"])
        self.assertIsNone(practice_game_view(self.store, game_id, self.stranger, 7))
        with self.store._connection(write=True) as connection:
            bot = connection.execute("SELECT * FROM guest_sessions WHERE guest_id = ?", (binding.opponent_guest_id,)).fetchone()
            self.assertEqual(1, bot["is_system_account"])
            self.assertIsNotNone(bot["revoked_at"])
            self.assertIsNone(connection.execute("""
                SELECT 1 FROM room_members WHERE room_id = ? AND guest_id = ?
            """, (room.room_id, binding.opponent_guest_id)).fetchone())
            connection.execute("UPDATE room_seats SET guest_id = ? WHERE room_id = ? AND seat = 'B'",
                               (self.stranger, room.room_id))
        self.assertIsNone(practice_script_for_game(self.store, game_id))

    def test_competitive_readers_omit_practice_rooms_and_completed_results(self):
        setup = self.new_setup()
        room = create_practice_room(self.store, self.owner, setup, practice_opponent_deck(setup.opponent_recipe), ({}, {}))
        self.assertNotIn(room.room_id, {row["room_id"] for row in _public_rooms(self.store)})
        spec = self.store.start_spec(room.room_id, self.owner)
        game_id = "d" * 32
        self.store.commit_started_game(room.room_id, game_id, "fixture", 1, expected_roster=spec.roster, save_record=lambda: None)
        with self.store._connection() as connection:
            for guest in (self.owner, self.stranger):
                self.assertEqual([], public_game_rows(connection, game_id, guest))
        self.store.update_game_state(game_id, 2, "complete")
        with self.store._connection(write=True) as connection:
            self.assertEqual([], pending_profile_outcomes(connection, self.owner, utc_now()))
            save_profile_outcomes(connection, [("A", utc_now(), game_id, 2)])
            self.assertIsNone(connection.execute("SELECT 1 FROM profile_game_outcomes WHERE game_id = ?", (game_id,)).fetchone())
            self.assertEqual([], profile_game_history(connection, self.owner)["games"])
        metrics = ProfileMetrics(self.store.path, self.store.path.parent / "games")
        self.assertEqual([], metrics._jobs())
        activity = metrics.activity(self.owner)
        self.assertEqual((0, 0), (activity["analyzed_games"], activity["pending_games"]))
        self.assertEqual("complete", practice_library(self.store, self.owner)["runs"][0]["status"])

    def test_routes_recheck_ownership_and_reject_changed_catalog_before_room_creation(self):
        setup = self.new_setup()
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=self.store, settings=SimpleNamespace(game_root=self.store.path.parent))
        app.add_middleware(PrivateResponseHeaders)
        register_practice_routes(app)
        owner = {"Authorization": "Bearer " + self.owner_token}
        stranger = {"Authorization": "Bearer " + self.stranger_token}
        start = f"/api/v1/me/practice/setups/{setup.setup_id}/start"
        with TestClient(app) as client:
            self.assertEqual(401, client.get("/api/v1/me/practice").status_code)
            history = client.get("/api/v1/me/practice", headers=owner)
            self.assertEqual("private, no-store", history.headers["cache-control"])
            self.assertEqual([setup.summary()], history.json()["setups"])
            self.assertEqual([], client.get("/api/v1/me/practice", headers=stranger).json()["setups"])
            self.assertEqual(404, client.post(start, headers=stranger).status_code)
            with patch("server.practice_routes._catalog_hash", return_value="b" * 64):
                stale = client.post(start, headers=owner)
            self.assertEqual(409, stale.status_code)
            self.assertIn("original card catalog", stale.json()["detail"])
        with self.store._connection() as connection:
            self.assertEqual(0, connection.execute("SELECT COUNT(*) FROM practice_rooms").fetchone()[0])


class PracticeAppRestartTests(unittest.TestCase):
    def test_reopens_committed_practice_and_restores_the_passing_seat(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            card_path = root / "cards.sqlite3"
            fixtures = ROOT / "tests" / "fixtures"
            build_fixture_database([
                fixtures / "bound-effect-program-cards.json",
                fixtures / "browser-lifecycle-cards.json",
                fixtures / "activated-self-transform-cards.json",
            ], card_path)
            settings = ServerSettings(
                card_db=card_path, database=root / "server.sqlite3", game_root=root / "games",
                bulk_dir=root / "bulk", card_snapshot_dir=root / "snapshots", image_cache=root / "images",
                static_dir=root / "web", auto_update_cards=False,
            )

            async def stop_before_runner(_runtime, _actor):
                return None

            # Leave a durably committed opening decision for the restored actor.
            app = create_app(settings)
            with patch("server.app.attach_practice_runner", new=stop_before_runner), TestClient(app) as client:
                account = client.post("/api/v1/guests", json={"display_name": "Practice owner"})
                self.assertEqual(201, account.status_code, account.text)
                session = account.json()
                owner = session["guest"]["guest_id"]
                auth = {"Authorization": "Bearer " + session["access_token"]}
                deck = fixture_deck()
                saved = app.state.runtime.store.save_library_deck(
                    owner, deck, fingerprint=deck_list_fingerprint(deck), previous_id=None,
                )
                setup_response = client.post("/api/v1/me/practice/setups", headers=auth, json={
                    "name": "Persisted opening", "deck_id": saved["id"], "first_player": "B",
                })
                self.assertEqual(201, setup_response.status_code, setup_response.text)
                setup = setup_response.json()["setup"]
                run = client.post(f"/api/v1/me/practice/setups/{setup['setup_id']}/start", headers=auth)
                self.assertEqual(201, run.status_code, run.text)
                game_id = run.json()["game_id"]
                game_path = f"/api/v1/games/{game_id}"
                before = client.get(game_path, headers=auth).json()["game"]
                self.assertEqual((0, ["pilot:B"]), (before["commands"], before["pending_principals"]))

            with TestClient(create_app(settings)) as client:
                stop_at = monotonic() + 8
                while True:
                    response = client.get(game_path, headers=auth)
                    self.assertEqual(200, response.status_code, response.text)
                    after = response.json()["game"]
                    if after["commands"] > before["commands"] or monotonic() >= stop_at:
                        break
                    sleep(.04)
                self.assertEqual((1, ["pilot:A"]), (after["commands"], after["pending_principals"]))
                self.assertEqual(
                    {"setup_id": setup["setup_id"], "name": "Persisted opening", "blocked": False},
                    after["practice"],
                )
                runs = client.get("/api/v1/me/practice", headers=auth).json()["runs"]
                self.assertEqual([game_id], [row["game_id"] for row in runs])
            with CardDatabase(card_path) as database:
                result = replay_record(settings.game_root / game_id, database, verify=True)
            self.assertTrue(result["ok"], result)


class TutorialExitTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "browser-lifecycle-cards.json",
            fixtures / "activated-self-transform-cards.json",
        ], root / "cards.sqlite3")
        self.games = root / "games"
        settings = ServerSettings(
            card_db=root / "cards.sqlite3", database=root / "server.sqlite3", game_root=self.games,
            bulk_dir=root / "bulk", card_snapshot_dir=root / "snapshots", image_cache=root / "images",
            static_dir=root / "web", auto_update_cards=False,
        )
        # Use the real lesson endpoint, actor and writer with small decks and no background moves.
        self.enterContext(patch("server.practice.student_deck", return_value=fixture_deck()))
        self.enterContext(patch("server.practice_routes.opponent_decks",
                                return_value=(practice_opponent_deck("passing-v1"),)))
        self.enterContext(patch("server.practice_routes.LessonPool.take", return_value=None))
        self.enterContext(patch("server.app.attach_practice_runner", return_value=None))
        self.client = self.enterContext(TestClient(create_app(settings)))
        self.runtime = self.client.app.state.runtime
        self.store = self.runtime.store
        guest, self.token = self.store.create_guest("Student")
        self.owner = guest["guest_id"]
        self.headers = {"Authorization": "Bearer " + self.token}

    def lesson(self):
        response = self.client.post("/api/v1/me/practice/learn/duel", headers=self.headers)
        self.assertEqual(201, response.status_code, response.text)
        return response.json()["game_id"]

    def exit(self, game, **headers):
        return self.client.delete(f"/api/v1/games/{game}/room-membership", headers={**self.headers, **headers})

    def departures(self, game):
        with self.store._connection() as db:
            return [row[0] for row in db.execute(
                "SELECT guest_id FROM game_room_departures WHERE game_id = ?", (game,),
            )]

    def test_active_and_paused_exit_retains_record_and_unrelated_lesson(self):
        import json
        from server.request_auth import COOKIE_NAME

        first = self.lesson()
        second = self.lesson()
        self.client.cookies.set(COOKIE_NAME, self.token)
        for _ in range(2):
            with self.client.websocket_connect(f"/api/v1/games/{first}/stream",
                                               headers={"origin": "http://testserver"}) as socket:
                self.assertEqual("pilot:A", socket.receive_json()["packet"]["principal"])
            self.assertEqual("active", self.store.game_row(first)["status"])
            self.assertEqual([], self.departures(first))
        paused = self.client.post(f"/api/v1/games/{second}/stop", headers=self.headers, json={"reason": "Lesson break"})
        self.assertEqual(200, paused.status_code, paused.text)
        for game, status in ((first, "active"), (second, "paused")):
            with self.subTest(status=status):
                row = self.store.game_row(game)
                self.assertEqual(status, row["status"])
                path = self.games / game / "manifest.json"
                before = json.loads(path.read_bytes())
                response = self.exit(game)
                self.assertEqual(200, response.status_code, response.text)
                self.assertEqual({"left": True}, response.json())
                closed = json.loads(path.read_bytes())
                self.assertEqual(("aborted", None, False), (closed["status"], closed["winner"], closed["draw"]))
                self.assertEqual("aborted", closed["abort_reason"]["kind"])
                self.assertEqual(before["final_state_hash"], closed["final_state_hash"])
                self.assertEqual("aborted", self.store.game_row(game)["status"])
                self.assertEqual(row["state_revision"], self.store.game_row(game)["state_revision"])
                self.assertEqual((row["room_id"], "A"), self.store.game_access(game, self.owner))
                with patch.object(self.runtime, "abandon_game") as repeated:
                    self.assertEqual(200, self.exit(game).status_code)
                    repeated.assert_not_called()
                self.assertEqual(closed, json.loads(path.read_bytes()))
                self.assertEqual([self.owner], self.departures(game))
                if game == first:
                    self.assertEqual("paused", self.store.game_row(second)["status"])
                    self.assertEqual([], self.departures(second))

    def test_foreign_spectator_bad_tab_and_revoked_session_cannot_end_lesson(self):
        from server.request_auth import COOKIE_NAME

        game = self.lesson()
        stranger, other = self.store.create_guest("Student")
        self.client.cookies.set(COOKIE_NAME, self.token)
        url = f"/api/v1/games/{game}/room-membership"
        self.assertEqual(403, self.client.delete(url).status_code)
        self.assertEqual(401, self.exit(game, Authorization="Bearer invalid").status_code)
        self.assertEqual(400, self.exit(game, **{"X-Commander-Tab": "invalid"}).status_code)
        self.assertEqual(403, self.exit(game, Authorization="Bearer " + other).status_code)
        with self.store._connection(write=True) as db:
            db.execute("INSERT INTO room_members(room_id, guest_id, spectator, joined_at) "
                       "SELECT room_id, ?, 1, ? FROM games WHERE game_id = ?", (stranger["guest_id"], utc_now(), game))
        with patch.object(self.runtime, "abandon_game") as abort:
            self.assertEqual(200, self.exit(game, Authorization="Bearer " + other).status_code)
            abort.assert_not_called()
        real = self.runtime.abandon_game

        async def revoke_before_admission(game_id, reason, *, admit):
            self.store.revoke_session(self.token)
            await real(game_id, reason, admit=admit)

        with patch.object(self.runtime, "abandon_game", new=revoke_before_admission):
            self.assertEqual(403, self.exit(game).status_code)
        self.assertEqual("active", self.store.game_row(game)["status"])
        self.assertEqual([], self.departures(game))

    def test_concurrent_exit_and_failed_close_are_retryable(self):
        from quorune.runtime import GameLifecycleConflict

        game = self.lesson()
        with patch.object(self.runtime, "abandon_game", side_effect=GameLifecycleConflict("Still active")):
            self.assertEqual(409, self.exit(game).status_code)
        self.assertEqual([], self.departures(game))
        self.assertEqual("active", self.store.game_row(game)["status"])

        async def concurrent_exits():
            # Both requests must read active before either queues its abort.
            barrier = asyncio.Barrier(2)
            real = self.runtime.abandon_game

            async def race(game_id, reason, *, admit):
                await asyncio.wait_for(barrier.wait(), timeout=5)
                await real(game_id, reason, admit=admit)

            with patch.object(self.runtime, "abandon_game", new=race):
                await asyncio.gather(*(self.runtime.leave_game_room(game, self.owner, self.token) for _ in range(2)))

        self.client.portal.call(concurrent_exits)
        self.assertEqual("aborted", self.store.game_row(game)["status"])
        self.assertEqual([self.owner], self.departures(game))


class PracticePolicyTests(unittest.TestCase):
    def test_responding_opponent_only_spends_life_on_its_own_legal_offer(self):
        p = offered("priority", "pass")
        p["state"] = {"turn": {"step": "declare_blockers"}, "stack": [], "players": {"B": {
            "hand": [{"id": "spell", "n": "Hatred"}], "bf": [{"id": "cat", "n": "Savannah Lions"}],
            "life": 40,
        }}}
        fallback = ("pass", {})
        self.assertEqual(fallback, academy_action("response", p, fallback))
        p["decision"]["legal_actions"].append({"id": "cast:spell", "action": "cast", "card": "spell"})
        self.assertEqual(("cast:spell", {"x": 34, "targets": ["cat"]}), academy_action("response", p, fallback))
        p["state"]["stack"] = [{"id": "prior"}]
        self.assertEqual(fallback, academy_action("response", p, fallback))
        self.assertIsNone(academy_action("response", {**p, "principal": "pilot:A"}, fallback))

    def test_only_the_exact_scripted_actor_and_closed_offers_are_used(self):
        keep = offered("mulligan.declare", "keep")
        self.assertEqual(("keep", {}), _script_action(keep))
        self.assertIsNotNone(_boundary(keep, "B"))
        for foreign in (offered("priority", "pass", seat="A"), offered("priority", "pass", principal="pilot:A")):
            self.assertIsNone(_boundary(foreign, "B"))
        self.assertEqual(("pass", {}), _script_action(offered("priority", "pass")))
        constraint = {"declaration_constraints": {"maximum_requirements": 0, "restrictions": []}}
        self.assertEqual(("attack", {"attackers": {}}), _script_action(offered("combat.attackers", "attack", constraint)))
        self.assertEqual(("block", {"blocks": {}}), _script_action(offered("combat.blockers", "block", constraint)))
        constraint["declaration_constraints"]["maximum_requirements"] = 1
        self.assertIsNone(_script_action(offered("combat.attackers", "attack", constraint)))
        self.assertIsNone(_script_action(offered("choice.apnap", "choose", {"options": ["B01"]})))
        self.assertEqual(("discard", {"cards": ["B21", "B03"]}), _script_action(offered(
            "cleanup.discard", "discard", {"count": 2, "hand": [{"id": "B21"}, {"id": "B03"}, {"id": "B01"}]},
        )))
        self.assertIsNone(_script_action(offered(
            "cleanup.discard", "discard", {"count": 2, "hand": [{"id": "B01"}, {"id": "B01"}]},
        )))


class PracticeActorTests(unittest.IsolatedAsyncioTestCase):
    async def test_unsupported_offer_holds_only_its_actual_boundary(self):
        hub = ProjectionHub()
        held = asyncio.Event()
        observations = []
        marked = []
        game_id = "practice-unsupported"
        active = {"status": "active", "state_revision": 3, "pending_principals": ["pilot:B"]}

        async def inspect():
            return dict(active)

        async def observe(principal, *, cursor_key, include_lifecycle):
            observations.append((principal, cursor_key, include_lifecycle))
            return {"packet": offered("choice.apnap", "choose", {"options": ["private"]}), "lifecycle": dict(active)}

        async def drop(cursor):
            observations.append(cursor)

        async def illegal_command(*_arguments):
            self.fail("The passing seat must hold an unsupported mandatory choice.")

        loop = asyncio.get_running_loop()
        actor = SimpleNamespace(game_id=game_id, inspect=inspect, observe=observe, drop_projection_cursor=drop,
                                command=illegal_command)

        def mark(revision, decision_id):
            marked.append((revision, decision_id))
            loop.call_soon_threadsafe(held.set)
            return True

        task = asyncio.create_task(run_practice_seat(
            actor=actor, hub=hub, binding=PracticeScript(game_id, "room", "bot"),
            still_bound=lambda: True, hold=mark,
        ))
        try:
            await asyncio.wait_for(held.wait(), timeout=3)
            active["status"] = "complete"
            hub.notify(game_id)
            await asyncio.wait_for(task, timeout=3)
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        self.assertEqual([(3, "actual-boundary")], marked)
        self.assertEqual("pilot:B", observations[0][0])
        self.assertEqual(observations[0][1], observations[-1])

    async def test_native_turns_pause_restore_and_replay_keep_the_human_manual(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "cards.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json"], path)
            with CardDatabase(path) as db:
                deck = fixture_deck()
                config = GameConfig(seed=27, auto_pass_empty_priority=False, manual_active_main_phase=True)
                session = CommanderSession.create(db, {"A": deck, "B": deck}, first_player="B", config=config)
                await self._practice_turns(session, root, db)

    async def _practice_turns(self, session, root, db):
        hub, manager = ProjectionHub(), GameManager()
        game_id = session.state.game_id
        binding = PracticeScript(game_id, "fixture-room", "fixture-bot")
        holds = []

        async def start(current):
            actor = await manager.add(GameService(current), publish_command_change=hub.notify)
            task = asyncio.create_task(run_practice_seat(
                actor=actor, hub=hub, binding=binding, still_bound=lambda: True,
                hold=lambda revision, decision: holds.append((revision, decision)) or True,
            ))
            return actor, task

        async def stop(task):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await manager.remove(game_id)

        actor, task = await start(session)
        try:
            async with asyncio.timeout(12):
                while not session.commands:
                    await asyncio.sleep(.02)
            self.assertEqual(["pilot:B"], [command["principal"] for command in session.commands])
            self.assertEqual(["pilot:A"], session.pending_principals())
            await self._human(actor, "keep", 0)
            await self._advance_owner(actor, session, 1)
            await actor.pause("Pause practice fixture")
            old_commands = list(session.commands)
            session.save(root / "saved")
        finally:
            await stop(task)
        restored = CommanderSession.load(db, root / "saved", verify_rules=True)
        self.assertEqual(old_commands, restored.commands)
        actor, task = await start(restored)
        try:
            self.assertEqual("paused", (await actor.inspect())["status"])
            self.assertEqual(old_commands, restored.commands)
            await actor.resume()
            hub.notify(game_id)
            await self._advance_owner(actor, restored, 4)
            self.assertTrue(any(event.code == "cleanup.discard" and event.actor == "B" for event in restored.state.events))
            self.assertTrue(any(command["client_command_id"].startswith("practice-seat-") for command in restored.commands))
            self.assertTrue(all(command["principal"] == "pilot:B" for command in restored.commands
                                if command["client_command_id"].startswith("practice-seat-")))
            self.assertEqual([], holds)
            restored.save(root / "final")
            self.assertTrue(replay_record(root / "final", db, verify=True)["ok"])
        finally:
            await stop(task)

    async def _human(self, actor, action, serial):
        packet = (await actor.observe("pilot:A", cursor_key="practice-test-owner", include_lifecycle=True))["packet"]
        decision = packet["decision"]
        self.assertEqual("A", decision["actor"])
        choices = {"attackers": {}} if action == "attack" else {"blocks": {}} if action == "block" else {}
        if action == "discard":
            choices = {"cards": [row["id"] for row in decision["ctx"]["hand"][:decision["ctx"]["count"]]]}
        result = await actor.command("pilot:A", CommandEnvelope(
            protocol_version=PROTOCOL_VERSION, game_id=actor.game_id, command_id=f"practice-human-{serial}",
            decision_id=decision["id"], action_id=action, capability=decision["cap"],
            expected_view_revision=packet["view_revision"], choices=choices,
        ))
        self.assertTrue(result.ok, result.summary)

    async def _advance_owner(self, actor, session, turn):
        actions = {"priority": "pass", "combat.attackers": "attack", "combat.blockers": "block", "cleanup.discard": "discard"}
        async with asyncio.timeout(40):
            while session.state.turn_sequence < turn:
                life = await actor.inspect()
                self.assertEqual("active", life["status"])
                if "pilot:A" not in life["pending_principals"]:
                    await asyncio.sleep(.01)
                    continue
                self.assertIn(session.state.pending_decision.kind, actions)
                await self._human(actor, actions[session.state.pending_decision.kind], len(session.commands))
