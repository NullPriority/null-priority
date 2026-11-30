from __future__ import annotations

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.persistence import initialize_sqlite
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from server import match_profile_metrics as metrics
from server.profile_metrics import ProfileMetrics


GAME_ID = "profile-metrics-fixture"
REVISION = 24
SEATS = ("A", "B")


def _dump(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def _dump_rows(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def _event(code, *, actor=None, turn=1, details=None, changed_objects=(),
           active_player="A", phase="precombat_main", step="main"):
    return {"code": code, "actor": actor, "turn": turn, "details": details or {},
            "changed_objects": list(changed_objects), "active_player": active_player,
            "phase": phase, "step": step}


def _damage(source, target, amount, *, combat=False, commander=False, prevented=0, battle=False):
    return {
        "source_controller": source, "source_owner": "B", "target": target,
        "amount": amount, "prevented_amount": prevented, "combat": combat,
        "source_is_commander": commander, "target_kind": "permanent" if battle else "player",
        "target_types": ["battle"] if battle else [],
        "source_physical_commander_identities": ["hidden commander A", "hidden commander B"],
    }


class SavedMetricCoherenceTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def _record(self, events=(), *, typed_casts=(), history_turn=1, players=None):
        rows = [_event("game.created", turn=0, details={"turn_order": list(SEATS)}),
                *events, _event("game.win", actor="A")]
        for index, row in enumerate(rows, start=1):
            row["revision"] = min(index, REVISION)
            row["id"] = index
        state = {
            "game_id": GAME_ID, "revision": REVISION, "game_over": True, "pending_decision": None,
            "config": {"trace_level": "debug"}, "events": [], "capabilities": {}, "winner": "A",
            "draw": False, "turn_order": list(SEATS), "event_sequence": len(rows),
            "players": {
                seat: {
                    "seat": seat, "name": "Private display name", "turns_begun": 0, "stats": {},
                    "commander_casts": {}, "mulligans_taken": 0, **(players or {}).get(seat, {}),
                }
                for seat in SEATS
            },
            "turn_history": {"turn_sequence": history_turn, "events": list(typed_casts)},
        }
        final = authoritative_state_hash(state)
        checkpoint = {"schema_version": 3, "kind": "authoritative-checkpoint", "state": state,
                      "state_hash": final, "active_capabilities": []}
        manifest = {
            "schema_version": 3, "record_schema_version": 3, "record_type": "mtg-commander-game",
            "status": "complete", "trace_level": "debug", "game_id": GAME_ID,
            "ended_at": "2026-11-28T00:00:00Z", "winner": "A", "draw": False,
            "final_state_hash": final, "turn_order": list(SEATS), "player_count": 2,
            "players": [{"seat": seat, "name": "Private metadata"} for seat in SEATS],
        }
        commands = [{"sequence": 1, "before_state_hash": "a" * 64, "after_state_hash": final}]
        _dump(self.root / "manifest.json", manifest)
        _dump(self.root / "checkpoint.json", checkpoint)
        _dump_rows(self.root / "events.jsonl", rows)
        _dump_rows(self.root / "commands.jsonl", commands)
        return manifest, checkpoint, rows, commands

    def _reduce(self, game_id=GAME_ID, revision=REVISION):
        return metrics.reduce_game_metrics(self.root, expected_game_id=game_id, expected_state_revision=revision)

    def test_timing_counts_committed_actions_and_marks_only_missing_seat_metrics_unavailable(self):
        pre = _event("stack.cast", actor="A", details={"from": "hand", "payment": {}})
        post = _event("stack.cast", actor="A", phase="postcombat_main",
                      details={"from": "hand", "payment": {"W": 1}})
        reactive = _event("stack.cast", actor="B", details={"from": "hand", "payment": {}})
        in_draw = _event("card.draw", actor="A", phase="beginning", step="draw", details={"count": 1})
        outside_draw = _event("card.draw", actor="A", active_player="B", phase="beginning",
                              step="draw", details={"count": 2})
        opening = _event("card.draw", actor="A", turn=0, details={"count": 7})
        stats = {"A": {"stats": {"cards_drawn_by_turn": {"0": 7, "1": 3}}}}
        self._record([opening, pre, post, reactive, in_draw, outside_draw], players=stats)
        totals = self._reduce()
        self.assertEqual((1, 1, 0, 1, 2), tuple(totals["A"][key] for key in (
            "spells_cast_precombat_main", "spells_cast_postcombat_main", "spells_cast_on_other_turns",
            "cards_drawn_in_own_draw_step", "cards_drawn_outside_own_draw_step",
        )))
        self.assertEqual(1, totals["B"]["spells_cast_on_other_turns"])
        self.assertEqual((1, 0, 0), (totals["A"]["games_won"], totals["A"]["games_drawn"], totals["B"]["games_won"]))

        del reactive["phase"]
        del pre["active_player"]
        del outside_draw["step"]
        self._record([opening, pre, post, reactive, in_draw, outside_draw], players=stats)
        totals = self._reduce()
        self.assertEqual((2, 3, 1), tuple(totals["A"][key] for key in ("spells_cast", "cards_drawn", "games_won")))
        self.assertNotIn("spells_cast_precombat_main", totals["A"])
        self.assertNotIn("spells_cast_on_other_turns", totals["B"])
        self.assertNotIn("cards_drawn_in_own_draw_step", totals["A"])
        self.assertEqual(0, totals["B"]["cards_drawn_in_own_draw_step"])

    def test_attribution_uses_committed_results_and_excludes_private_text_and_double_counts(self):
        rows = [
            _event("turn.begin", actor="A", details={"extra": False}),
            _event("turn.begin", actor="B", details={"extra": True}),
            _event("card.draw", actor="A", turn=0, details={"count": 7}),
            _event("card.draw", actor="A", details={"count": 1}),
            _event("card.draw.private", actor="A", details={"cards": ["Hidden hand card"]}),
            _event("token.create", actor="A", details={"objects": ["Hidden token one", "Hidden token two"],
                                                       "base_quantity": 1}),
            _event("stack.cast", actor="A", details={"from": "command", "payment": {"W": 1, "C": 2}},
                   changed_objects=["cast-body"]),
            _event("stack.cast", actor="B", details={"from": "exile", "payment": {}}, changed_objects=["cast-instant"]),
            _event("stack.copy", actor="B"),
            _event("stack.activate", actor="A"),
            _event("mana.ability", actor="A"),
            _event("land.play", actor="A"),
            _event("mulligan.bottom", actor="B", turn=0, details={"count": 1}),
            _event("combat.attack", actor="A", details={"attackers": {"creature": "B"}}),
            _event("combat.block", actor="B", details={"blocks": {"one blocker": ["first", "second"]}}),
            _event("combat.block", actor="B", details={"automatic": True, "blocks": {}}),
            _event("combat.damage", details={"damage_events": [
                _damage("A", "B", 4, combat=True, commander=True, prevented=2),
                _damage("A", "B", 0, combat=True, commander=True, prevented=3),
                _damage("A", "damage-the-battle", 6, combat=True, battle=True),
            ]}),
            _event("effect.damage", actor="A", details={"damage_event": _damage("B", "A", 2)}),
            _event("effect.life", actor="B", details={"life_players": [
                {"player": "A", "resolved_gain": 3, "resolved_loss": 1, "delta": 2},
                {"player": "B", "resolved_gain": 0, "resolved_loss": 4, "delta": -4},
            ]}),
            _event("battle.protector.chosen", actor="A", details={"protector": "B"}),
            _event("player.eliminated", actor="B", details={"reason": "conceded"}),
        ]
        typed = [
            {"kind": "spell_cast", "actor": "A", "object_incarnation": "cast-body@1", "types": ["creature"]},
            {"kind": "spell_cast", "actor": "B", "object_incarnation": "cast-instant@1", "types": ["instant"]},
        ]
        self._record(rows, typed_casts=typed, players={
            "A": {"turns_begun": 1, "commander_casts": {"commander identity": 1}, "stats": {
                "tokens_created_by_turn": {"1": 2}, "cards_drawn_by_turn": {"0": 7, "1": 1},
            }},
            "B": {"turns_begun": 1, "mulligans_taken": 1},
        })
        result = self._reduce()
        self.assertEqual({
            "creatures_cast": 1, "damage_dealt": 4, "damage_received": 2,
            "commander_damage_dealt": 4, "battle_damage_dealt": 6, "commander_casts": 1,
            "tokens_created": 2, "cards_drawn": 1, "turns_played": 1,
            "abilities_activated": 1, "mana_abilities_activated": 1, "lands_played": 1,
            "life_gained_by_logged_effects": 3, "life_lost_by_logged_effects": 1,
            "creatures_declared_attacking": 1,
        }, {key: result["A"][key] for key in (
            "creatures_cast", "damage_dealt", "damage_received", "commander_damage_dealt",
            "battle_damage_dealt", "commander_casts", "tokens_created", "cards_drawn", "turns_played",
            "abilities_activated", "mana_abilities_activated", "lands_played",
            "life_gained_by_logged_effects", "life_lost_by_logged_effects", "creatures_declared_attacking",
        )})
        self.assertEqual(
            (0, 1, 1, 4, 5, 4, 1, 1, 1, 1, 1, 1),
            tuple(result["B"][key] for key in (
                "creatures_cast", "spells_cast_from_exile", "stack_copies", "damage_received",
                "damage_prevented", "commander_damage_received", "mulligans_taken",
                "opening_cards_bottomed", "extra_turns_played", "creatures_declared_blocking",
                "battle_protector_assignments", "concessions",
            )),
        )
        self.assertEqual(set(metrics.PROFILE_METRIC_KEYS), set(result["A"]))
        self.assertEqual(3, result["A"]["mana_paid_for_cast_spells"])
        self.assertEqual(0, result["B"]["mana_paid_for_cast_spells"])
        self.assertEqual(1, result["B"]["block_declarations"])
        for value in ("Hidden", "commander identity", "Private"):
            self.assertNotIn(value, json.dumps(result))

    def test_missing_attribution_is_separate_from_legitimate_zero(self):
        self._record()
        empty = self._reduce()
        self.assertEqual(set(metrics.PROFILE_METRIC_KEYS), set(empty["A"]))
        self.assertEqual(1, empty["A"]["games_won"])
        self.assertEqual({0}, {amount for key, amount in empty["A"].items() if key != "games_won"})
        self._record([
            _event("stack.cast", actor="A", turn=1, details={"from": "hand"}, changed_objects=["old-cast"]),
            _event("stack.cast", actor="B", turn=2, details={"from": "hand"}, changed_objects=["last-cast"]),
            _event("combat.damage", details={"assignments": []}),
            _event("effect.life", details={"player": "A", "delta": 7}),
        ], typed_casts=[{"actor": "B", "kind": "spell_cast", "object_incarnation": "last-cast@1",
                          "types": ["creature"]}], history_turn=2)
        partial = self._reduce()
        self.assertEqual(1, partial["A"]["spells_cast"])
        for seat in SEATS:
            for omitted in ("creatures_cast", "damage_dealt", "life_gained_by_logged_effects",
                            "mana_paid_for_cast_spells"):
                self.assertNotIn(omitted, partial[seat])

    def test_rejects_incomplete_stale_or_noncanonical_component_sets(self):
        manifest, checkpoint, rows, commands = self._record()
        self.assertIsNone(self._reduce(game_id="different-game"))
        self.assertIsNone(self._reduce(revision=REVISION - 1))
        for mutation in ("manifest", "checkpoint", "events", "commands", "duplicate", "terminal"):
            with self.subTest(component=mutation):
                self._record()
                if mutation == "manifest":
                    _dump(self.root / "manifest.json", {**manifest, "status": "in_progress"})
                elif mutation == "checkpoint":
                    _dump(self.root / "checkpoint.json", {**checkpoint, "state_hash": "f" * 64})
                elif mutation == "events":
                    _dump_rows(self.root / "events.jsonl", rows[1:])
                elif mutation == "commands":
                    _dump_rows(self.root / "commands.jsonl", [{**commands[0], "after_state_hash": "f" * 64}])
                elif mutation == "duplicate":
                    value = (self.root / "events.jsonl").read_text(encoding="utf-8")
                    (self.root / "events.jsonl").write_text(
                        value.replace('"id": 1', '"id": 1, "id": 1'), encoding="utf-8",
                    )
                else:
                    _dump_rows(self.root / "events.jsonl", [rows[0], {**rows[1], "actor": "B"}])
                self.assertIsNone(self._reduce())

    def test_rejects_uncommitted_counters_and_truncated_or_oversized_rows(self):
        self._record([_event("token.create", actor="A", details={"objects": ["extra token"]})])
        self.assertIsNone(self._reduce())
        self._record()
        with patch.object(metrics, "_MAX_JOURNAL_ROW_BYTES", 25):
            self.assertIsNone(self._reduce())
        events = self.root / "events.jsonl"
        events.write_bytes(events.read_bytes().rstrip(b"\r\n"))
        self.assertIsNone(self._reduce())

    def test_terminal_manifest_checks_exact_event_bytes_and_retains_legacy(self):
        manifest, _, _, _ = self._record()
        totals = self._reduce()
        self.assertIsNotNone(totals)
        events = self.root / "events.jsonl"
        journal = events.read_bytes()
        digest = hashlib.sha256(journal).hexdigest()
        manifest_path = self.root / "manifest.json"
        _dump(manifest_path, {**manifest, "events_sha256": digest})
        self.assertEqual(totals, self._reduce())

        reformatted = journal.replace(b'"id": 1', b'"id":  1', 1)
        self.assertNotEqual(journal, reformatted)
        events.write_bytes(reformatted)
        self.assertIsNone(self._reduce())
        _dump(manifest_path, manifest)
        self.assertEqual(totals, self._reduce())

        _dump(manifest_path, {**manifest, "events_sha256": None})
        self.assertIsNone(self._reduce())

    def test_rejects_record_that_changes_during_reduction(self):
        self._record()
        read = metrics._file
        manifest_reads = 0

        def rotate(path, limit):
            nonlocal manifest_reads
            raw = read(path, limit)
            if path.name == "manifest.json":
                manifest_reads += 1
                if manifest_reads == 2:
                    return raw + b"\n"
            return raw

        with patch.object(metrics, "_file", side_effect=rotate):
            self.assertIsNone(self._reduce())
        self.assertEqual(2, manifest_reads)


class SavedMetricsNativeRecordTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        directory = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        bolt_fixture = json.loads((fixtures / "announced-x-public-damage-set-cards.json").read_bytes())
        bolt_fixture["cards"] = [item for item in bolt_fixture["cards"] if item["name"] == "Lightning Bolt"]
        bolt_ids = {item["oracle_id"] for item in bolt_fixture["cards"]}
        bolt_fixture["rulings"] = [item for item in bolt_fixture.get("rulings", []) if item["oracle_id"] in bolt_ids]
        _dump(directory / "bolt.json", bolt_fixture)
        path = directory / "profile-metrics.sqlite3"
        build_fixture_database([fixtures / "announced-destruction-controller-tokens-cards.json",
                                directory / "bolt.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Metrics record", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def test_complete_native_record_reduces_replayed_casts_damage_and_replaced_tokens(self):
        game = self.session(14431003)
        game.state.config.trace_level = "debug"
        bears = self.add(game.engine, "Grizzly Bears", zone="hand")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        coup = self.add(game.engine, "Martial Coup", zone="hand")
        self.add(game.engine, "Parallel Lives")
        self.prepare(game, mana={"C": 5, "G": 1, "R": 1, "W": 2})
        self.checkpoint(game)

        self.cast(game, "A", bears)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", bolt, ["B"])
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        action = self.action(game, "A", coup)
        result = game.act("pilot:A", {"action_id": action["id"], "x": 4, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(8, sum(card.is_token and card.zone == "battlefield" for card in game.state.cards.values()))

        for seat in "BCD":
            self.priority(game, seat)
            result = game.act("pilot:" + seat, {"action_id": "concede", "confirm_concede": True})
            self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.game_over)
        self.assertEqual("A", game.state.winner)
        with TemporaryDirectory() as directory:
            record = Path(directory) / "games" / game.state.game_id
            game.save(record)
            manifest = json.loads((record / "manifest.json").read_bytes())
            self.assertEqual(
                hashlib.sha256((record / "events.jsonl").read_bytes()).hexdigest(),
                manifest["events_sha256"],
            )
            reduced = metrics.reduce_game_metrics(
                record, expected_game_id=game.state.game_id, expected_state_revision=game.state.revision,
            )
            self.assertIsNotNone(reduced)
            self.assertEqual((3, 1, 3, 8, 1, 0), tuple(reduced["A"][key] for key in (
                "spells_cast", "creatures_cast", "damage_dealt", "tokens_created", "turns_played", "cards_drawn",
            )))
            self.assertEqual((3, 1), (reduced["B"]["damage_received"], reduced["B"]["concessions"]))
            self.assertEqual(9, reduced["A"]["mana_paid_for_cast_spells"])
            self.assertEqual(0, reduced["B"]["mana_paid_for_cast_spells"])
            self.assertEqual(3, reduced["A"]["spells_cast_precombat_main"])
            self.assertEqual(0, reduced["A"]["spells_cast_on_other_turns"])
            replay = replay_record(record, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(authoritative_state_hash(game.state), replay["final_state_hash"])
            # Reuse the exact replay-verified native game as a pre-digest record.
            manifest.pop("events_sha256")
            _dump(record / "manifest.json", manifest)
            self._check_historical_backfill(record, game.state, reduced["A"])

    def _check_historical_backfill(self, record, state, seat_metrics):
        database = record.parent.parent / "server.sqlite3"
        initialize_sqlite(database)
        service = ProfileMetrics(database, record.parent)
        with closing(sqlite3.connect(database)) as db, db:
            db.executemany(
                """INSERT INTO guest_sessions(guest_id, token_hash, display_name, created_at, expires_at)
                   VALUES (?, ?, 'Synthetic pilot', '2000', '2099')""",
                [(seat, "fixture-" + seat) for seat in state.turn_order],
            )
            db.execute(
                """INSERT INTO rooms(room_id, owner_guest_id, invite_code_hash, visibility, status,
                                     seat_count, format_profile, seed, created_at, updated_at)
                   VALUES ('fixture-room', 'A', 'fixture-invite', 'private', 'complete', ?, 'commander', 1, '2000', '2000')""",
                (len(state.turn_order),),
            )
            db.executemany("INSERT INTO room_seats(room_id, seat, guest_id) VALUES ('fixture-room', ?, ?)",
                           [(seat, seat) for seat in state.turn_order])
            db.execute(
                """INSERT INTO games(game_id, room_id, status, record_path, state_revision, created_at, updated_at)
                   VALUES (?, 'fixture-room', 'complete', ?, ?, '2000', '2000')""",
                (state.game_id, str(record), state.revision),
            )
            db.execute(
                """INSERT INTO profile_game_metrics(game_id, state_revision, metrics_version, seat, metrics_json, xp)
                   VALUES (?, ?, 2, 'A', '{"turns_played":1}', 100)""",
                (state.game_id, state.revision),
            )
        self.assertEqual(1, service.activity("A")["pending_games"])
        self.assertEqual(1, service._process_batch())
        activity = service.activity("A")
        self.assertEqual(seat_metrics, activity["totals"])
        self.assertEqual(48, activity["progression"]["xp"])
        restarted = ProfileMetrics(database, record.parent)
        restarted._audit_batch()
        self.assertEqual(0, restarted._process_batch())
        self.assertEqual(activity, restarted.activity("A"))
