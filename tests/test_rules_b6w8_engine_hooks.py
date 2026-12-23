"""B6w8 live tests for Master Warcraft follow-ups and CR 608.2f engine hook."""

from __future__ import annotations

import copy
import unittest

from common import keep_all, load_assets, make_session
from declaration_support import compiled_declaration_fragments
from quorune.choice_forms import build_action_form
from quorune.errors import GameRuleError
from quorune.model import CardInstance, CombatState, GameState, StackItem
from quorune.record import authoritative_state_hash
from quorune.rules.master_warcraft import (
    RULES_KEY as MW_RULES_KEY,
    attack_override_chooser,
    effective_block_chooser,
)
from quorune.rules.opponent_block_control import (
    RULES as OPPONENT_BLOCK_RULES_KEY,
    _validate_payment_frame,
)
from quorune.selection.apnap import (
    RESOLVED_RELATIVE_ORDER_CONTEXT,
    read_resolved_relative_action_order,
)
from quorune.semantic_choices.master_warcraft import (
    build_attack_override_offer,
    resolve_master_warcraft,
)
from native_database_fixture import native_database_teardown


class B6w8EngineHooksTests(unittest.TestCase):
    """Covers Master Warcraft choice_forms/payment-frame fixes and CR 608.2f hook."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_engine(self, seed: int, *, players: int = 4, combat: bool = False):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        if combat:
            engine.state.phase_index = 5
            engine.state.phase = "combat"
            engine.state.step = "declare_attackers"
            engine.state.combat = CombatState()
            engine.state.active_player = "A"
        session.commands.clear()
        session.decisions.clear()
        return session, engine

    @staticmethod
    def create_creature(engine, seat: str, name: str):
        characteristics = {
            "type_line": "Token Creature — Soldier",
            "oracle_text": "",
            "ability_fragments": compiled_declaration_fragments(name, ""),
            "power": "2",
            "toughness": "2",
        }
        ref = engine.create_token(
            seat,
            name=name,
            characteristics=characteristics,
            temporary_keywords=("Haste",),
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    def put_battlefield_creature(self, engine, owner: str, *, ref: str) -> CardInstance:
        for card in engine.state.cards.values():
            if (
                card.owner == owner
                and not card.is_commander
                and card.zone != "battlefield"
                and "creature" in str(engine._effective_card_data(card).get("type_line") or "").casefold()
            ):
                engine._remove_from_zone(card)
                engine._reset_zone_change(card, "battlefield")
                card.zone = "battlefield"
                card.controller = owner
                card.ref = ref
                card.known_to = list(engine.seats)
                card.revealed_to = list(engine.seats)
                engine.state.players[owner].zones["battlefield"].append(card.object_id)
                return card
        raise AssertionError(f"No creature found for seat {owner}")

    def test_b6w8_choice_forms_combat_attackers_accepts_string_refs_and_dicts(self) -> None:
        _, engine = self.make_engine(6088001, players=4, combat=True)
        resolve_master_warcraft(engine, actor="B", source_object_id="mw-form-1")

        # Pure string refs produced by build_attack_override_offer.
        offer = build_attack_override_offer(
            engine.state,
            attacking_seat="A",
            legal_candidate_refs=["atk-1", "atk-2"],
            required_refs=["atk-1"],
        )
        form = build_action_form({"action": "attack"}, decision_kind="combat.attackers", context=offer)
        self.assertIsNotNone(form)
        rows = form["fields"][0]["rows"]
        self.assertEqual(
            [row["value"] for row in rows],
            ["atk-1", "atk-2"],
        )
        self.assertEqual(
            [row["label"] for row in rows],
            ["atk-1", "atk-2"],
        )
        self.assertEqual(rows[0]["options"], [])

        # Mixed dicts and string refs, skipping empty/invalid entries.
        mixed_context = {
            "defenders": ["B", "C"],
            "candidates": [
                {"id": "atk-dict", "name": "Knight Alpha"},
                "atk-str",
                "",
                {},
                123,
            ],
            "declaration_constraints": {
                "domains": {"atk-dict": ["B"], "atk-str": ["C"]},
            },
        }
        mixed_form = build_action_form({"action": "attack"}, decision_kind="combat.attackers", context=mixed_context)
        mixed_rows = mixed_form["fields"][0]["rows"]
        self.assertEqual(len(mixed_rows), 2)
        self.assertEqual(mixed_rows[0]["value"], "atk-dict")
        self.assertEqual(mixed_rows[0]["label"], "Knight Alpha")
        self.assertEqual([opt["value"] for opt in mixed_rows[0]["options"]], ["B"])
        self.assertEqual(mixed_rows[1]["value"], "atk-str")
        self.assertEqual(mixed_rows[1]["label"], "atk-str")
        self.assertEqual([opt["value"] for opt in mixed_rows[1]["options"]], ["C"])

        # Negative: string (not a list/tuple of candidates) yields empty rows.
        bad_form = build_action_form(
            {"action": "attack"},
            decision_kind="combat.attackers",
            context={"candidates": "atk-1", "defenders": ["B"]},
        )
        self.assertEqual(bad_form["fields"][0]["rows"], [])

    def test_b6w8_master_warcraft_override_choice_form_end_to_end(self) -> None:
        _, engine = self.make_engine(6088002, players=4, combat=True)
        c1 = self.create_creature(engine, "A", "Silver Knight")
        c2 = self.create_creature(engine, "A", "Gold Knight")

        resolve_master_warcraft(engine, actor="B", source_object_id="mw-form-e2e")
        self.assertEqual(attack_override_chooser(engine.state, "A"), "B")

        engine._issue_attackers()
        pending = engine.state.pending_decision
        self.assertIsNotNone(pending)
        offer = pending.payload_by_actor["B"]
        form = build_action_form({"action": "attack"}, decision_kind=pending.kind, context=offer)
        self.assertIsNotNone(form)
        values = {row["value"] for row in form["fields"][0]["rows"]}
        self.assertEqual(values, {c1.ref, c2.ref})

    def test_b6w8_block_payment_frame_uses_effective_block_chooser(self) -> None:
        _, engine = self.make_engine(6088003, players=4, combat=True)
        engine.state.step = "declare_blockers"

        def make_frame(chooser_seat: str, defender_seat: str = "C") -> dict:
            return {
                "schema_version": 1,
                "defender": defender_seat,
                "chooser": chooser_seat,
                "blocks": {},
                "turn_sequence": engine.state.turn_sequence,
                "blocker_cursor": engine.state.combat.blocker_cursor,
            }

        # Positive: Master Warcraft alone (no opponent_block_control rule).
        resolve_master_warcraft(engine, actor="B", source_object_id="mw-blk-1")
        self.assertEqual(effective_block_chooser(engine.state, "C"), "B")
        _validate_payment_frame(engine, make_frame("B"), ["C"])
        with self.assertRaises(GameRuleError):
            _validate_payment_frame(engine, make_frame("D"), ["C"])

        # Interaction 1: earlier opponent_block_control (D), later Master Warcraft (B) -> B wins.
        mw_entry = engine.state.players["C"].stats[MW_RULES_KEY][0]
        early_ts = mw_entry["timestamp"] - 1
        engine.state.players["C"].stats[OPPONENT_BLOCK_RULES_KEY] = [
            {
                "schema_version": 1,
                "turn_sequence": engine.state.turn_sequence,
                "chooser": "D",
                "timestamp": early_ts,
            }
        ]
        self.assertEqual(effective_block_chooser(engine.state, "C"), "B")
        _validate_payment_frame(engine, make_frame("B"), ["C"])
        with self.assertRaises(GameRuleError):
            _validate_payment_frame(engine, make_frame("D"), ["C"])

        # Interaction 2: later opponent_block_control (D) overrides earlier Master Warcraft (B) -> D wins.
        late_ts = mw_entry["timestamp"] + 1
        engine.state.players["C"].stats[OPPONENT_BLOCK_RULES_KEY] = [
            {
                "schema_version": 1,
                "turn_sequence": engine.state.turn_sequence,
                "chooser": "D",
                "timestamp": late_ts,
            }
        ]
        self.assertEqual(effective_block_chooser(engine.state, "C"), "D")
        _validate_payment_frame(engine, make_frame("D"), ["C"])
        with self.assertRaises(GameRuleError):
            _validate_payment_frame(engine, make_frame("B"), ["C"])

    def test_b6w8_608_2f_continue_resolution_issues_relative_order_and_replays(self) -> None:
        session, engine = self.make_engine(6088004, players=3)
        engine.state.active_player = "B"
        self.assertEqual(["B", "C", "A"], engine.apnap_order())

        b1 = self.put_battlefield_creature(engine, "B", ref="b6w8-b1")
        b2 = self.put_battlefield_creature(engine, "B", ref="b6w8-b2")
        c1 = self.put_battlefield_creature(engine, "C", ref="b6w8-c1")
        c2 = self.put_battlefield_creature(engine, "C", ref="b6w8-c2")
        hand_before = len(engine.state.players["A"].zones["hand"])

        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S-b6w8-rel"),
            ref="S-b6w8-rel",
            kind="spell",
            controller="A",
            label="Test 608.2f Spell",
            card_object_id=None,
            default_destination="graveyard",
            visibility=list(engine.seats),
            context={"dynamic_effects": [], "currently_resolving": True},
        )
        engine.state.stack.append(item)

        effects = [
            {
                "op": "draw",
                "player": "A",
                "count": 1,
                "processing_mode": "individual",
                "non_simultaneous_reason": "Each affected subject is processed in sequence",
                "subjects": [
                    {"ref": b1.ref, "affected_player": "B", "kind": "object"},
                    {"ref": b2.ref, "affected_player": "B", "kind": "object"},
                    {"ref": c1.ref, "affected_player": "C", "kind": "object"},
                ],
            },
            {
                "op": "draw",
                "player": "A",
                "count": 1,
                "processing_mode": "individual",
                "non_simultaneous_reason": "Second sequential subject group",
                "subjects": [
                    {"ref": c1.ref, "affected_player": "C", "kind": "object"},
                    {"ref": c2.ref, "affected_player": "C", "kind": "object"},
                ],
            },
        ]
        engine._continue_resolution(
            stack_ref=item.ref,
            effects=effects,
            destination="graveyard",
            note="CR 608.2f live hook",
        )

        # Must pause for resolving controller A to order B's two subjects.
        pending = engine.state.pending_decision
        self.assertIsNotNone(pending)
        self.assertEqual(pending.kind, "choice.apnap")
        self.assertEqual(pending.actors, ["A"])
        self.assertEqual(pending.payload_by_actor["A"]["options"], [b1.ref, b2.ref])
        self.assertIsNone(read_resolved_relative_action_order(item))
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before)

        # Non-controller cannot answer.
        wrong_actor = session.act("pilot:B", {"action_id": "choose", "order": [b2.ref, b1.ref]})
        self.assertFalse(wrong_actor.ok)

        # Non-permutation is rejected.
        bad_perm = session.act("pilot:A", {"action_id": "choose", "order": [b1.ref, b1.ref]})
        self.assertFalse(bad_perm.ok)

        # Replay round-trip while paused preserves pending relative-order choice.
        paused_hash = authoritative_state_hash(engine.state)
        paused_restored = GameState.from_dict(copy.deepcopy(engine.state.to_dict()))
        self.assertEqual(authoritative_state_hash(paused_restored), paused_hash)

        # First valid ordering resumes, seals Effect 1's order on the live stack item,
        # executes draw 1 once, then pauses for Effect 2's distinct subject set (C's two).
        ok1 = session.act("pilot:A", {"action_id": "choose", "order": [b2.ref, b1.ref]})
        self.assertTrue(ok1.ok, ok1.summary)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)

        live_item = next(s for s in engine.state.stack if s.ref == item.ref)
        sealed1 = read_resolved_relative_action_order(live_item)
        self.assertIsNotNone(sealed1)
        self.assertEqual([s.ref for s in sealed1], [b2.ref, b1.ref, c1.ref])

        # Mid-resolution replay round-trip preserves sealed order on the live stack item.
        mid_hash = authoritative_state_hash(engine.state)
        mid_restored = GameState.from_dict(copy.deepcopy(engine.state.to_dict()))
        self.assertEqual(authoritative_state_hash(mid_restored), mid_hash)
        restored_item = next(s for s in mid_restored.stack if s.ref == item.ref)
        self.assertEqual(
            [s.ref for s in read_resolved_relative_action_order(restored_item)],
            [b2.ref, b1.ref, c1.ref],
        )

        pending2 = engine.state.pending_decision
        self.assertIsNotNone(pending2)
        self.assertEqual(pending2.kind, "choice.apnap")
        self.assertEqual(pending2.actors, ["A"])
        self.assertEqual(pending2.payload_by_actor["A"]["options"], [c1.ref, c2.ref])

        # Second valid ordering executes draw 2, finishes resolution, and grants priority to B.
        ok2 = session.act("pilot:A", {"action_id": "choose", "order": [c2.ref, c1.ref]})
        self.assertTrue(ok2.ok, ok2.summary)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 2)
        self.assertIsNotNone(engine.state.pending_decision)
        self.assertEqual(engine.state.pending_decision.kind, "priority")
        self.assertEqual(engine.state.pending_decision.actors, ["B"])

        final_hash = authoritative_state_hash(engine.state)
        final_restored = GameState.from_dict(copy.deepcopy(engine.state.to_dict()))
        self.assertEqual(authoritative_state_hash(final_restored), final_hash)

    def test_b6w8_608_2f_continue_resolution_single_subject_per_player_auto_resolves(self) -> None:
        _, engine = self.make_engine(6088005, players=3)
        engine.state.active_player = "B"
        b1 = self.put_battlefield_creature(engine, "B", ref="b6w8-single-b1")
        c1 = self.put_battlefield_creature(engine, "C", ref="b6w8-single-c1")
        hand_before = len(engine.state.players["A"].zones["hand"])

        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S-b6w8-single"),
            ref="S-b6w8-single",
            kind="spell",
            controller="A",
            label="Test 608.2f Single Subject Spell",
            card_object_id=None,
            default_destination="graveyard",
            visibility=list(engine.seats),
            context={"dynamic_effects": [], "currently_resolving": True},
        )
        engine.state.stack.append(item)

        engine._continue_resolution(
            stack_ref=item.ref,
            effects=[
                {
                    "op": "draw",
                    "player": "A",
                    "count": 1,
                    "processing_mode": "individual",
                    "non_simultaneous_reason": "One subject per player",
                    "subjects": [
                        {"ref": c1.ref, "affected_player": "C", "kind": "object"},
                        {"ref": b1.ref, "affected_player": "B", "kind": "object"},
                    ],
                }
            ],
            destination="graveyard",
            note="CR 608.2f auto-order APNAP",
        )
        self.assertIsNone(engine.state.pending_decision)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)
        sealed = read_resolved_relative_action_order(item)
        self.assertIsNotNone(sealed)
        # APNAP order is B, C, A so B precedes C.
        self.assertEqual([s.ref for s in sealed], [b1.ref, c1.ref])

    def test_b6w8_608_2f_continue_resolution_rejects_malformed_individual_effect(self) -> None:
        _, engine = self.make_engine(6088006, players=3)
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S-b6w8-bad"),
            ref="S-b6w8-bad",
            kind="spell",
            controller="A",
            label="Malformed 608.2f Spell",
            card_object_id=None,
            default_destination="graveyard",
            visibility=list(engine.seats),
            context={"dynamic_effects": [], "currently_resolving": True},
        )
        engine.state.stack.append(item)

        # Missing non_simultaneous_reason.
        with self.assertRaises(GameRuleError):
            engine._continue_resolution(
                stack_ref=item.ref,
                effects=[
                    {
                        "op": "draw",
                        "player": "A",
                        "count": 1,
                        "processing_mode": "individual",
                        "subjects": [],
                    }
                ],
                destination="graveyard",
                note="missing reason",
            )

        # Invalid subjects type.
        with self.assertRaises(GameRuleError):
            engine._continue_resolution(
                stack_ref=item.ref,
                effects=[
                    {
                        "op": "draw",
                        "player": "A",
                        "count": 1,
                        "processing_mode": "individual",
                        "non_simultaneous_reason": "test",
                        "subjects": "not-a-sequence",
                    }
                ],
                destination="graveyard",
                note="bad subjects",
            )

        # Simultaneous mode must not declare non_simultaneous_reason.
        with self.assertRaises(GameRuleError):
            engine._continue_resolution(
                stack_ref=item.ref,
                effects=[
                    {
                        "op": "draw",
                        "player": "A",
                        "count": 1,
                        "processing_mode": "simultaneous",
                        "non_simultaneous_reason": "contradictory",
                    }
                ],
                destination="graveyard",
                note="bad simultaneous",
            )


if __name__ == "__main__":
    unittest.main()
