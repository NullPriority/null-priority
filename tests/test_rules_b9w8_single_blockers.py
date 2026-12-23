"""Focused conformance tests for wave B9-w8 single- and 2-blocker CR review files.

Targets:
- CR 728.7 (cr-728-restarting-game.json): limited-range-of-influence restart involves all players.
- CR 707.10d (cr-707-copying.json): multi-target same-object legality filtering under 'could target' copying.
"""
from __future__ import annotations

from dataclasses import replace
import unittest

from common import keep_all, load_assets, make_session
from quorune.game_frame import GameFrame, Position
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.rules.cast_source_spell_copy import fixed_cast_copy_receivers
from quorune.rules.influence import influence_at_turn_start
from quorune.rules.variant_spec import Variant, VariantSpec, resolve_setup
from quorune.target_source import TargetingSource
from quorune.variant_setup import Card, Kind, Profile, Seat
from native_database_fixture import native_database_teardown


def _limited_range_planechase_position(
    *,
    radius: int = 1,
    controller: str = "B",
    eliminated: tuple[str, ...] = (),
) -> Position:
    seats_order = ("A", "B", "C", "D")
    seats = tuple(
        Seat(
            seat,
            tuple(Card(f"{seat}-plane-{i}", f"Plane {seat} {i}", Kind.PLANE, True) for i in range(10)),
        )
        for seat in seats_order
    )
    die = ("planeswalker", "chaos") + ("blank",) * 4
    spec = VariantSpec.resolve(Variant.FREE_FOR_ALL, seats_order, radius=radius)
    plan = resolve_setup(Profile.PLANECHASE, seats, 12, die=die, multiplayer=spec)
    players = {s: PlayerState(s, s) for s in seats_order}
    for seat in eliminated:
        players[seat].in_game = False
    state = GameState(
        "limited-range-parent",
        GameConfig(seed=12),
        players,
        {},
        {s: s for s in seats_order},
        {s: [] for s in seats_order},
        list(seats_order),
        None,
        None,
        revision=3,
    )
    for seat, player in players.items():
        for i in range(10):
            uid = f"{seat}{i}"
            zone = "library" if i < 8 else ("hand" if i == 8 else "battlefield")
            state.cards[uid] = CardInstance(uid, uid, uid, uid, seat, seat, zone)
            player.zones[zone].append(uid)
    state.stack.append(
        StackItem(
            "saved",
            "s",
            "ability",
            controller,
            "Restart the game",
            source_object_id=f"{controller}9",
            context={"currently_resolving": True},
        )
    )
    return Position(state, plan)


class RulesB9w8LimitedRangeRestartTests(unittest.TestCase):
    def test_b9w8_cr728_7_limited_range_restart_includes_all_active_players(self):
        position = _limited_range_planechase_position(radius=1, controller="B")
        self.assertEqual(position.setup.range_of_influence, 1)
        # Verify D is strictly outside B's range of influence 1.
        in_range = influence_at_turn_start(("A", "B", "C", "D"), 1).scope("B")
        self.assertEqual(set(in_range), {"A", "B", "C"})
        self.assertNotIn("D", in_range)

        frame = GameFrame.begin(position, stack_id="saved", seed=99, revision=3, restart=True)
        restarted = frame.opening.state
        self.assertEqual(restarted.turn_order, ["B", "C", "D", "A"])
        self.assertEqual(set(restarted.players), {"A", "B", "C", "D"})
        # Out-of-range seat D's battlefield permanent is shuffled into D's new library.
        self.assertIn("D9", restarted.players["D"].zones["library"])
        self.assertFalse(restarted.stack)
        self.assertFalse(restarted.game_over or restarted.draw or restarted.winner)

    def test_b9w8_cr728_7_limited_range_restart_excludes_eliminated_seat(self):
        # C is within B's radius 1 but already eliminated; D is outside radius 1 but active.
        position = _limited_range_planechase_position(radius=1, controller="B", eliminated=("C",))
        in_range = influence_at_turn_start(("A", "B", "C", "D"), 1).scope("B")
        self.assertIn("C", in_range)
        self.assertNotIn("D", in_range)

        frame = GameFrame.begin(position, stack_id="saved", seed=99, revision=3, restart=True)
        restarted = frame.opening.state
        self.assertEqual(restarted.turn_order, ["B", "D", "A"])
        self.assertEqual(set(restarted.players), {"A", "B", "D"})
        self.assertNotIn("C", restarted.players)
        self.assertNotIn("C9", restarted.cards)
        self.assertIn("D9", restarted.players["D"].zones["library"])

    def test_b9w8_cr728_7_limited_range_restart_replays_deterministically_without_parent_resume(self):
        position = _limited_range_planechase_position(radius=1, controller="B")
        reloaded = replace(position, state=GameState.from_dict(position.state.to_dict()))
        frame1 = GameFrame.begin(position, stack_id="saved", seed=99, revision=3, restart=True)
        frame2 = GameFrame.begin(reloaded, stack_id="saved", seed=99, revision=3, restart=True)
        self.assertEqual(frame1.opening.state.turn_order, frame2.opening.state.turn_order)
        for seat in ("A", "B", "C", "D"):
            self.assertEqual(
                frame1.opening.state.players[seat].zones["library"],
                frame2.opening.state.players[seat].zones["library"],
            )
        self.assertEqual(frame1.opening.setup.range_of_influence, 1)
        child = frame1.opening.state.transaction_snapshot()
        child.game_over = True
        child.winner = "B"
        with self.assertRaises(ValueError):
            frame1.resume(
                Position(child, frame1.opening.setup),
                revision=0,
                finish=lambda state, item, winner: state.stack.pop(),
                release=lambda state: None,
            )


class RulesB9w8CopyCouldTargetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.decks, cls.semantics = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _make_engine(self, seed: int):
        session = make_session(self.db, self.decks, self.semantics, seed=seed)
        keep_all(session)
        return session.engine

    def _make_spell(self, schema, target_refs: list[str], controller: str = "A") -> StackItem:
        return StackItem(
            stack_id="spell-1",
            ref="stack:spell-1",
            kind="spell",
            controller=controller,
            label="Dual Target Test Spell",
            targets=list(target_refs),
            context={
                "target_groups": {"g0": target_refs[:1], "g1": target_refs[1:]},
                "target_snapshots": {},
            },
        )

    def _source(self, controller: str = "A") -> TargetingSource:
        return TargetingSource.from_characteristics(
            "spell",
            {"type_line": "Instant", "colors": ["R"]},
            controller=controller,
            spell_owner=controller,
        )

    def test_b9w8_cr707_10d_multi_target_same_object_copy_filters_illegal(self):
        engine = self._make_engine(70710401)
        ok_ref = engine.create_token(
            "A",
            name="Legal Bear",
            characteristics={"type_line": "Creature — Bear", "power": "2", "toughness": "2"},
        )[0]
        shroud_ref = engine.create_token(
            "A",
            name="Shroud Bear",
            characteristics={
                "type_line": "Creature — Bear",
                "power": "2",
                "toughness": "2",
                "keywords": ["Shroud"],
                "oracle_text": "Shroud",
            },
        )[0]
        hexproof_ref = engine.create_token(
            "B",
            name="Opponent Hexproof Bear",
            characteristics={
                "type_line": "Creature — Bear",
                "power": "2",
                "toughness": "2",
                "keywords": ["Hexproof"],
                "oracle_text": "Hexproof",
            },
        )[0]
        schema = {
            "groups": [
                {"id": "g0", "min": 1, "max": 1, "types_all": ["creature"], "zones": ["battlefield"]},
                {"id": "g1", "min": 1, "max": 1, "types_all": ["creature"], "zones": ["battlefield"]},
            ]
        }
        spell = self._make_spell(schema, [ok_ref, ok_ref], controller="A")
        assignments = fixed_cast_copy_receivers(
            engine,
            spell,
            schema,
            (ok_ref, shroud_ref, hexproof_ref),
            actor="A",
            acting_source=self._source("A"),
        )
        self.assertEqual(list(assignments.keys()), [ok_ref])
        self.assertEqual(tuple(assignments[ok_ref].targets), (ok_ref, ok_ref))

    def test_b9w8_cr707_10d_rejects_partial_slot_legality_for_multi_target_spell(self):
        engine = self._make_engine(70710402)
        creature_ref = engine.create_token(
            "A",
            name="Only Creature",
            characteristics={"type_line": "Creature — Bear", "power": "2", "toughness": "2"},
        )[0]
        artifact_ref = engine.create_token(
            "A",
            name="Only Artifact",
            characteristics={"type_line": "Artifact", "oracle_text": ""},
        )[0]
        both_ref = engine.create_token(
            "A",
            name="Artifact Creature",
            characteristics={"type_line": "Artifact Creature — Golem", "power": "3", "toughness": "3"},
        )[0]
        schema = {
            "groups": [
                {"id": "g0", "min": 1, "max": 1, "types_all": ["creature"], "zones": ["battlefield"]},
                {"id": "g1", "min": 1, "max": 1, "types_all": ["artifact"], "zones": ["battlefield"]},
            ]
        }
        spell = self._make_spell(schema, [creature_ref, artifact_ref], controller="A")
        assignments = fixed_cast_copy_receivers(
            engine,
            spell,
            schema,
            (creature_ref, artifact_ref, both_ref),
            actor="A",
            acting_source=self._source("A"),
        )
        self.assertEqual(list(assignments.keys()), [both_ref])
        self.assertEqual(tuple(assignments[both_ref].targets), (both_ref, both_ref))

    def test_b9w8_cr707_10d_deduplicates_receivers_and_preserves_order(self):
        engine = self._make_engine(70710403)
        c1 = engine.create_token(
            "A",
            name="First Bear",
            characteristics={"type_line": "Creature — Bear", "power": "2", "toughness": "2"},
        )[0]
        c2 = engine.create_token(
            "A",
            name="Second Bear",
            characteristics={"type_line": "Creature — Bear", "power": "2", "toughness": "2"},
        )[0]
        schema = {
            "groups": [
                {"id": "g0", "min": 1, "max": 1, "types_all": ["creature"], "zones": ["battlefield"]},
                {"id": "g1", "min": 1, "max": 1, "types_all": ["creature"], "zones": ["battlefield"]},
            ]
        }
        spell = self._make_spell(schema, [c1, c2], controller="A")
        assignments = fixed_cast_copy_receivers(
            engine,
            spell,
            schema,
            (c2, c1, c2),
            actor="A",
            acting_source=self._source("A"),
        )
        self.assertEqual(list(assignments.keys()), [c2, c1])
        self.assertEqual(tuple(assignments[c2].targets), (c2, c2))
        self.assertEqual(tuple(assignments[c1].targets), (c1, c1))


if __name__ == "__main__":
    unittest.main()
