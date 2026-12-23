"""Focused CR 405.3 verification and CR 613.10 audit witnesses (Rules B1-w5)."""

from __future__ import annotations

import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from common import keep_all, load_assets
from quorune.all_player_turn_rule_model import AllPlayerTurnRule, ResolvedAllPlayerTurnRule
from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
from quorune.errors import GameRuleError
from quorune.model import CardInstance, GameConfig
from quorune.qualified_hexproof import TURN_PLAYER_COLOR_HEXPROOF
from quorune.record import checkpoint_envelope, replay_record
from quorune.semantic_runtime.player_target_protection import (
    current_player_protection_characteristics,
    current_player_target_keywords,
)
from quorune.semantics import SemanticProgram
from quorune.session import CommanderSession
from quorune.trigger_batches import (
    PendingTriggerItem,
    TriggerBatchError,
    begin_pending_trigger_placement,
    complete_pending_trigger_group,
    create_pending_trigger_batch,
)
from quorune.trigger_processing import (
    begin_pending_trigger_batch,
    collect_trigger_items,
    complete_trigger_order,
    enqueue_trigger_batch,
)
from quorune.turn_match_outcome_model import ResolvedTurnMatchOutcomeProtection
from native_database_fixture import native_database_teardown


def _pending_item(ref: str, controller: str, label: str) -> PendingTriggerItem:
    return PendingTriggerItem.from_dict(
        {
            "stack_id": f"stack:{ref}",
            "ref": ref,
            "kind": "triggered_ability",
            "controller": controller,
            "label": label,
        }
    )


class Cr405_3SimultaneousStackOrderTests(unittest.TestCase):
    """Positive, negative, interaction, multiplayer, and replay witnesses for CR 405.3."""

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _make_four_player_session(self, seed: int):
        decks = {"A": self.mishra, "B": self.zimone, "C": self.mishra, "D": self.zimone}
        session = CommanderSession.create(
            self.db,
            decks,
            first_player="A",
            seed=seed,
            config=GameConfig(
                seed=seed,
                semantic_policy="arbitrate_or_pause",
                auto_pass_empty_priority=False,
            ),
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.stack.clear()
        engine.state.pending_trigger_batches.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def _register_test_triggers(self, engine, specs: list[tuple[str, str, str]]) -> None:
        """specs: (seat, suffix, label)."""
        used_oracles: set[str] = set()
        for seat, suffix, label in specs:
            source = next(
                card
                for card in engine.state.cards.values()
                if card.owner == seat
                and card.zone == "library"
                and card.oracle_id not in used_oracles
                and "Aura" not in str(engine._effective_card_data(card).get("type_line") or "")
                and any(
                    kind in str(engine._effective_card_data(card).get("type_line") or "")
                    for kind in ("Artifact", "Creature", "Land")
                )
            )
            used_oracles.add(source.oracle_id)
            engine.move_card(source.object_id, "battlefield", controller=seat, log=False)
            self.assertEqual("battlefield", source.zone)
            engine.semantics.put(
                SemanticProgram(
                    key=f"{source.oracle_id}:b1w5:{seat}:{suffix}",
                    label=label,
                    oracle_id=source.oracle_id,
                    ability_id=f"b1w5:{seat}:{suffix}",
                    active_zone="battlefield",
                    event="test.b1w5.simultaneous",
                    effects=[],
                )
            )

    def test_405_3_four_player_apnap_and_same_controller_relative_ordering_with_replay(self):
        session = self._make_four_player_session(405301)
        engine = session.engine
        # Rotate active player so APNAP order is B -> C -> D -> A.
        engine.state.active_player = "B"
        self.assertEqual(["B", "C", "D", "A"], list(engine.apnap_order()))

        self._register_test_triggers(
            engine,
            [
                ("A", "1", "A-one"),
                ("A", "2", "A-two"),
                ("B", "1", "B-one"),
                ("B", "2", "B-two"),
                ("C", "1", "C-only"),
                ("D", "1", "D-one"),
                ("D", "2", "D-two"),
            ],
        )
        sources = [card for card in engine.state.cards.values() if card.zone == "battlefield"]
        triggered = collect_trigger_items(engine, "test.b1w5.simultaneous", {}, sources=sources)
        self.assertEqual(7, len(triggered))
        enqueue_trigger_batch(engine, triggered)
        self.assertTrue(begin_pending_trigger_batch(engine))

        # Capture checkpoint right after the simultaneous batch is queued.
        session.initial_checkpoint = checkpoint_envelope(engine.state)

        # Prompt order must follow APNAP: B (2 items) -> C auto-placed (1 item) -> D (2 items) -> A (2 items).
        desired_orders = [
            ("B", ["B-two", "B-one"]),
            ("D", ["D-two", "D-one"]),
            ("A", ["A-two", "A-one"]),
        ]
        for seat, chosen_labels in desired_orders:
            self.assertEqual("trigger.order", engine.state.pending_decision.kind)
            self.assertEqual([seat], list(engine.state.pending_decision.actors))
            # Negative: a non-owning seat cannot submit this player's order.
            other_seat = next(s for s in ("A", "B", "C", "D") if s != seat)
            packet = session.packet(f"pilot:{seat}", full=True)
            by_label = {item["label"]: item["id"] for item in packet["decision"]["ctx"]["triggers"]}
            self.assertEqual(set(chosen_labels), set(by_label))
            denied = scenario.rejected_action_without_message(self, session.act,
                f"pilot:{other_seat}",
                {
                    "action_id": "order",
                    "triggers": [by_label[label] for label in chosen_labels],
                    "reason": "Non-owner attempting to order another player's simultaneous objects.",
                },
            )

            res = scenario.accepted_action(self, session.act,
                f"pilot:{seat}",
                {
                    "action_id": "order",
                    "triggers": [by_label[label] for label in chosen_labels],
                    "reason": f"Choose {seat}'s bottom-to-top relative stack order under CR 405.3.",
                },
            )

        # Bottom-to-top: active player B lowest, then C, then D, then A on top.
        self.assertEqual(
            ["B-two", "B-one", "C-only", "D-two", "D-one", "A-two", "A-one"],
            [item.label for item in engine.state.stack],
        )
        self.assertEqual("B", engine.state.priority_player)

        with tempfile.TemporaryDirectory() as tmp:
            record_dir = Path(tmp) / "cr-405-3-4p"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(3, replay["commands"])

    def test_405_3_mixed_ordinary_and_delayed_triggers_share_one_apnap_batch_and_replay(self):
        session = self._make_four_player_session(405302)
        engine = session.engine
        engine.state.active_player = "C"
        self.assertEqual(["C", "D", "A", "B"], list(engine.apnap_order()))

        self._register_test_triggers(
            engine,
            [
                ("C", "ord", "C-ordinary"),
                ("A", "ord", "A-ordinary"),
            ],
        )
        engine.schedule_delayed_trigger(
            controller="C",
            label="C-delayed",
            event_kind="test.b1w5.simultaneous",
            condition={},
            stack_template={"label": "C-delayed"},
        )
        engine.schedule_delayed_trigger(
            controller="A",
            label="A-delayed",
            event_kind="test.b1w5.simultaneous",
            condition={},
            stack_template={"label": "A-delayed"},
        )
        sources = [card for card in engine.state.cards.values() if card.zone == "battlefield"]
        triggered = collect_trigger_items(engine, "test.b1w5.simultaneous", {}, sources=sources)
        self.assertEqual(4, len(triggered))
        enqueue_trigger_batch(engine, triggered)
        self.assertTrue(begin_pending_trigger_batch(engine))

        session.initial_checkpoint = checkpoint_envelope(engine.state)

        for seat, chosen in (("C", ["C-delayed", "C-ordinary"]), ("A", ["A-delayed", "A-ordinary"])):
            self.assertEqual([seat], list(engine.state.pending_decision.actors))
            by_label = {
                item["label"]: item["id"]
                for item in session.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["triggers"]
            }
            res = scenario.accepted_action(self, session.act,
                f"pilot:{seat}",
                {
                    "action_id": "order",
                    "triggers": [by_label[label] for label in chosen],
                    "reason": "Order simultaneous ordinary and delayed triggers together.",
                },
            )

        self.assertEqual(
            ["C-delayed", "C-ordinary", "A-delayed", "A-ordinary"],
            [item.label for item in engine.state.stack],
        )
        with tempfile.TemporaryDirectory() as tmp:
            record_dir = Path(tmp) / "cr-405-3-mixed"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(2, replay["commands"])

    def test_405_3_negative_rejections_wrong_controller_duplicates_missing_foreign_and_stale(self):
        raw_batch = create_pending_trigger_batch(
            batch_id="batch-1",
            ref="TB1",
            items=[
                _pending_item("T-A1", "A", "A one"),
                _pending_item("T-A2", "A", "A two"),
                _pending_item("T-B1", "B", "B one"),
                _pending_item("T-B2", "B", "B two"),
            ],
            apnap_order=("B", "A"),
            turn_sequence=1,
            priority_epoch=1,
        )
        # Cannot complete before placement starts.
        with self.assertRaises(TriggerBatchError):
            complete_pending_trigger_group(raw_batch, controller="B", refs=("T-B1", "T-B2"))

        started = begin_pending_trigger_placement(raw_batch, apnap_order=("B", "A"))
        assert started is not None
        # Wrong controller rejected.
        with self.assertRaises(TriggerBatchError):
            complete_pending_trigger_group(started, controller="A", refs=("T-B1", "T-B2"))
        # Duplicate, missing, foreign, and empty orderings rejected.
        for bad_refs in (
            ("T-B1", "T-B1"),
            ("T-B1",),
            ("T-B1", "T-B2", "T-A1"),
            ("T-B1", "FOREIGN"),
            (),
        ):
            with self.subTest(bad_refs=bad_refs):
                with self.assertRaises(TriggerBatchError):
                    complete_pending_trigger_group(started, controller="B", refs=bad_refs)

        # Valid completion places active player B's chosen order first, leaving A's group.
        ordered_b, remaining = complete_pending_trigger_group(started, controller="B", refs=("T-B2", "T-B1"))
        self.assertEqual(("T-B2", "T-B1"), tuple(item.ref for item in ordered_b))
        assert remaining is not None
        self.assertEqual(("A",), tuple(group.controller for group in remaining.groups))

        # Stale / non-first continuation fails closed in complete_trigger_order.
        host = SimpleNamespace(
            state=SimpleNamespace(pending_trigger_batches=[remaining]),
        )
        with self.assertRaises(GameRuleError):
            complete_trigger_order(
                host,
                controller="A",
                values=["T-A1", "T-A2"],
                continuation={"trigger_batch_id": "other-batch", "trigger_refs": ["T-A1", "T-A2"]},
            )
        with self.assertRaises(GameRuleError):
            complete_trigger_order(
                host,
                controller="A",
                values=["T-A1", "T-A2"],
                continuation={"trigger_batch_id": "batch-1", "trigger_refs": ["T-A1"]},
            )


class Cr613_10PlayerEffectAuditTests(unittest.TestCase):
    """Audit witnesses documenting what CR 613.10 player-affecting effects sit outside timestamp order."""

    def test_613_10_audit_object_layers_exclude_players_and_player_grants_lack_unified_timestamp_order(self):
        # 1. evaluate_continuous_effects handles object layers 1-7 only, never player grants.
        base = CharacteristicState(name="Grizzly Bears", card_types={"Creature"}, power=2, toughness=2)
        evaluated = evaluate_continuous_effects(base, ())
        self.assertEqual("Grizzly Bears", evaluated.characteristics["name"])

        # 2. Journaled player-level continuous records carry explicit timestamps.
        turn_rule = ResolvedAllPlayerTurnRule(
            effect_id="PR1",
            source_id="S1",
            timestamp=10,
            rule=AllPlayerTurnRule.HEXPROOF,
            player="A",
        )
        outcome_rule = ResolvedTurnMatchOutcomeProtection(
            effect_id="PR2",
            source_id="S2",
            timestamp=20,
            controller="A",
        )
        self.assertEqual(10, turn_rule.timestamp)
        self.assertEqual(20, outcome_rule.timestamp)

        # 3. Player keyword/protection readers aggregate un-timestamped stats flags and battlefield
        #    iteration order rather than one shared post-object timestamped CR 613.10 evaluator.
        card = CardInstance(
            object_id="perm:1",
            ref="P1",
            oracle_id="oracle:1",
            printed_name="Leyline Fixture",
            owner="A",
            controller="A",
            zone="battlefield",
        )
        player = SimpleNamespace(
            zones={"battlefield": [card.object_id]},
            stats={
                TURN_PLAYER_COLOR_HEXPROOF: ["R"],
                "protection_from_everything_until_next_turn": True,
            },
        )
        host = SimpleNamespace(
            state=SimpleNamespace(players={"A": player}, cards={card.object_id: card}, continuous_effects=[turn_rule], active_player="A"),
            active_seats=("A",),
            semantics={},
            _effective_ability_fragments=lambda _card: (),
            semantic_program_is_current_trusted=lambda _program: False,
        )
        keywords = current_player_target_keywords(host, "A")
        self.assertIsInstance(keywords, frozenset)
        self.assertIn("hexproof", keywords)
        self.assertTrue(any("red" in kw for kw in keywords))

        protection = current_player_protection_characteristics(host, "A")
        self.assertEqual(1, len(protection["ability_fragments"]))
        self.assertEqual("everything", protection["ability_fragments"][0]["value"]["quality_kind"])


if __name__ == "__main__":
    unittest.main()
