"""Focused rw-603 conformance and regression tests for CR 603.1a, 603.1b, 603.6, and 603.11.

Every test method uses a globally unique `test_rw603_*` name.
"""

from __future__ import annotations

import json
import unittest

from common import keep_all, load_assets, make_session
from quorune.effect_runtime.linked_zone_movement import _apply_move_if_in_zone
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import register_generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticProgram
from quorune.stack_counter import counter_stack_item, stack_item_can_be_countered
from quorune.trigger_discovery import dispatch_semantic_event
from quorune.turn_history import all_event_kinds_occurred_this_turn
from quorune.turn_history_model import TurnHistory, TurnHistoryEvent
from quorune.zone_trigger_events import normalized_zone_trigger_events
from tests.test_zone_trigger_events import occurrence


class Rw603TriggerRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.stack.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def _add_card(
        self,
        session,
        *,
        seat: str,
        name: str,
        ref: str,
        zone: str,
        controller: str | None = None,
        public: bool = True,
    ) -> CardInstance:
        engine = session.engine
        record = self.db.lookup(name)
        viewers = list(engine.seats) if public else []
        card = CardInstance(
            object_id=f"rw603:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=controller or seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            acquired_control_turn_count=-1,
            known_to=viewers,
            revealed_to=list(viewers),
        )
        engine.state.cards[card.object_id] = card
        owner_zone = controller or seat if zone == "battlefield" else seat
        engine.state.players[owner_zone].zones[zone].append(card.object_id)
        if not any(
            program.trust_level == "trusted"
            for program in engine.semantics.programs_for_oracle(record.oracle_id)
        ):
            register_generated_programs(
                self.db,
                engine.semantics,
                (record,),
                trust_level="provisional",
                capability_registry=self.capabilities,
                capability_profile=engine.state.config.review_profile,
                promote_exact_runtime_handlers=True,
                promote_exact_capability_declarations=True,
            )
        return card

    @staticmethod
    def _register_program(
        engine,
        source: CardInstance,
        *,
        suffix: str,
        event: str,
        active_zone: str = "battlefield",
        provenance: dict | None = None,
    ) -> str:
        key = f"rw603:{source.oracle_id}:{suffix}"
        engine.semantics.put(
            SemanticProgram(
                key=key,
                label=key,
                oracle_id=source.oracle_id,
                ability_id=f"rw603-{suffix}",
                active_zone=active_zone,
                event=event,
                effects=[],
                provenance=dict(provenance or {}),
            )
        )
        return key

    # --- CR 603.6 ---

    def test_rw603_6_strict_counter_and_identity_reject_coercion_and_stale_incarnation(
        self,
    ) -> None:
        session = self._session(6036001)
        engine = session.engine
        card = self._add_card(
            session, seat="A", name="Sol Ring", ref="rw603-dest", zone="graveyard"
        )
        card.zone_change_counter = 1
        exact_counter = card.zone_change_counter
        exact_identity = card.logical_object_id

        # Negative: wrong zone fails closed without moving the card.
        self.assertIsNone(
            _apply_move_if_in_zone(
                engine,
                {
                    "op": "move_if_in_zone",
                    "card": card.ref,
                    "from": "exile",
                    "destination": "battlefield",
                    "expected_zone_change_counter": exact_counter,
                    "expected_object_identity": exact_identity,
                },
                actor="A",
                operation="move_if_in_zone",
                reason="rw603 wrong zone",
            )
        )
        self.assertEqual("graveyard", card.zone)

        # Negative: bool/str counters and non-str identities must not coerce.
        bad_expectations = (
            {"expected_zone_change_counter": True, "expected_object_identity": exact_identity},
            {"expected_zone_change_counter": "1", "expected_object_identity": exact_identity},
            {"expected_zone_change_counter": exact_counter, "expected_object_identity": 123},
            {"expected_zone_change_counter": exact_counter, "expected_object_identity": True},
        )
        for bad in bad_expectations:
            before = len(engine.state.events)
            result = _apply_move_if_in_zone(
                engine,
                {
                    "op": "move_if_in_zone",
                    "card": card.ref,
                    "from": "graveyard",
                    "destination": "battlefield",
                    **bad,
                },
                actor="A",
                operation="move_if_in_zone",
                reason="rw603 malformed identity",
            )
            self.assertIsNone(result)
            self.assertEqual("graveyard", card.zone)
            self.assertTrue(
                any(
                    event.code == "effect.linked_object_missing"
                    and event.details.get("reason") == "object_identity_changed"
                    for event in engine.state.events[before:]
                )
            )

        # Negative: leaving and returning creates a new incarnation.
        engine.move_card(card.object_id, "exile", log=False)
        engine.move_card(card.object_id, "graveyard", log=False)
        self.assertNotEqual(exact_identity, card.logical_object_id)
        self.assertIsNone(
            _apply_move_if_in_zone(
                engine,
                {
                    "op": "move_if_in_zone",
                    "card": card.ref,
                    "from": "graveyard",
                    "destination": "battlefield",
                    "expected_zone_change_counter": exact_counter,
                    "expected_object_identity": exact_identity,
                },
                actor="A",
                operation="move_if_in_zone",
                reason="rw603 stale incarnation",
            )
        )
        self.assertEqual("graveyard", card.zone)

        # Positive: exact current int counter + str logical identity succeeds.
        moved = _apply_move_if_in_zone(
            engine,
            {
                "op": "move_if_in_zone",
                "card": card.ref,
                "from": "graveyard",
                "destination": "battlefield",
                "controller": "A",
                "expected_zone_change_counter": card.zone_change_counter,
                "expected_object_identity": card.logical_object_id,
            },
            actor="A",
            operation="move_if_in_zone",
            reason="rw603 exact incarnation",
        )
        self.assertIs(moved, card)
        self.assertEqual("battlefield", card.zone)

    def test_rw603_6_hidden_zone_move_and_replay_determinism(self) -> None:
        def run():
            session = self._session(6036002)
            engine = session.engine
            card = self._add_card(
                session,
                seat="A",
                name="Sol Ring",
                ref="rw603-hidden",
                zone="battlefield",
                public=False,
            )
            engine.move_card(card.object_id, "library", controller="A", log=False)
            opponent_packet = json.dumps(session.packet("pilot:B", full=True))
            self.assertNotIn(card.ref, opponent_packet)
            events = normalized_zone_trigger_events(
                occurrence(
                    origin="battlefield",
                    destination="library",
                    object_id=card.object_id,
                    card_ref=card.ref,
                    previous_logical_object_id="rw603:rw603-hidden@1",
                    current_logical_object_id="rw603:rw603-hidden@2",
                    zone_change_counter=2,
                )
            )
            return [event.kind for event in events]

        self.assertEqual(run(), run())

    # --- CR 603.1a ---

    def test_rw603_1a_uncounterable_trigger_copy_stays_uncounterable(self) -> None:
        session = self._session(6031001)
        engine = session.engine
        source = self._add_card(
            session, seat="A", name="Sol Ring", ref="rw603-unc", zone="battlefield"
        )
        unc_key = self._register_program(
            engine,
            source,
            suffix="unc-copy",
            event="custom.rw603.unc",
            provenance={"cant_be_countered": True},
        )
        copied = StackItem(
            stack_id="rw603:unc-copy",
            ref="S991",
            kind="triggered_ability_copy",
            controller="A",
            label="uncounterable copy",
            source_object_id=source.object_id,
            semantic_key=unc_key,
            visibility=list(engine.seats),
            context={"cant_be_countered": False},
        )
        engine.state.stack.append(copied)
        self.assertFalse(stack_item_can_be_countered(engine, copied))
        counter_stack_item(engine, copied.ref, countered_by="B", reason="stifle")
        self.assertIn(copied, engine.state.stack)
        counter_stack_item(engine, copied.ref, as_rule=True, reason="rules")
        self.assertNotIn(copied, engine.state.stack)

    # --- CR 603.1b ---

    def test_rw603_1b_turn_history_all_event_kinds_requires_matching_turn_and_actor(
        self,
    ) -> None:
        self.assertIsNone(
            all_event_kinds_occurred_this_turn(
                None, turn_sequence=2, required_kinds=("spell_cast", "land_played")
            )
        )
        history = TurnHistory(
            turn_sequence=2,
            land_play_history_version=1,
            events=[
                TurnHistoryEvent("spell_cast", actor="A", object_incarnation="s1@1"),
                TurnHistoryEvent("land_played", actor="A", object_incarnation="l1@1"),
            ],
        )
        self.assertIsNone(
            all_event_kinds_occurred_this_turn(
                history, turn_sequence=3, required_kinds=("spell_cast", "land_played")
            )
        )
        self.assertTrue(
            all_event_kinds_occurred_this_turn(
                history,
                turn_sequence=2,
                required_kinds=("spell_cast", "land_played"),
                actor="A",
            )
        )
        self.assertFalse(
            all_event_kinds_occurred_this_turn(
                history,
                turn_sequence=2,
                required_kinds=("spell_cast", "land_played"),
                actor="B",
            )
        )

    # --- CR 603.11 ---

    def test_rw603_11_linked_static_paragraph_guard_and_unlinked_sibling(self) -> None:
        session = self._session(6031101)
        engine = session.engine
        source = self._add_card(
            session, seat="A", name="Sol Ring", ref="rw603-para", zone="battlefield"
        )
        linked_key = self._register_program(
            engine,
            source,
            suffix="linked-para",
            event="custom.rw603.para",
            provenance={"linked_static_paragraph": "front:p1"},
        )
        unlinked_key = self._register_program(
            engine,
            source,
            suffix="unlinked-para",
            event="custom.rw603.para",
        )

        for bad_context in (
            {},
            {"authorizing_paragraph": ""},
            {"authorizing_paragraph": "   "},
            {"authorizing_paragraph": "front:p2"},
            {"authorizing_paragraph": 42},
        ):
            batch: list[StackItem] = []
            dispatch_semantic_event(
                engine, "custom.rw603.para", bad_context, trigger_batch=batch
            )
            keys = {item.semantic_key for item in batch}
            self.assertNotIn(linked_key, keys)
            self.assertIn(unlinked_key, keys)

        matched: list[StackItem] = []
        dispatch_semantic_event(
            engine,
            "custom.rw603.para",
            {"authorizing_paragraph": "front:p1"},
            trigger_batch=matched,
        )
        self.assertEqual(
            {linked_key, unlinked_key}, {item.semantic_key for item in matched}
        )


if __name__ == "__main__":
    unittest.main()
