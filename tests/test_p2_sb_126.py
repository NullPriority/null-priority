"""Unit tests for P2 Stage B batch ``p2-sb-126`` (``p2-b4-06``).

Covers:
- Wire spec registration and handler lookup via ``load_p2_wire_spec_handlers()``
- Real DB ``oracle_id`` verification for Urge to Feed and Biogenic Upgrade
- Urge to Feed Layer 7c -3/-3 + optional untapped Vampire tapping/+1/+1 counters
- Urge to Feed toughness-3 Vampire self-target ruling (survives at toughness 1)
- Urge to Feed illegal target fizzle (no -3/-3, no tapping, no counters)
- Urge to Feed choice validation and no-Vampire auto-continue
- Biogenic Upgrade 1/2/3 target counter distribution & doubling
- Biogenic Upgrade partial illegal target ruling (lost counters, not redistributed)
- Biogenic Upgrade all-illegal fizzle and distribution validation errors
- Stack effect binder for both spells
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, Event, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.tokens_counters_urge_biogenic_runtime import (
    BIOGENIC_DIST_FIRST_1_SECOND_2,
    BIOGENIC_DIST_FIRST_2_SECOND_1,
    BIOGENIC_UPGRADE_DIST_OP,
    BIOGENIC_UPGRADE_NAME,
    BIOGENIC_UPGRADE_OP,
    BIOGENIC_UPGRADE_ORACLE_ID,
    URGE_TO_FEED_NAME,
    URGE_TO_FEED_OP,
    URGE_TO_FEED_ORACLE_ID,
    URGE_TO_FEED_TAP_OP,
    BiogenicUpgradeIntent,
    UrgeToFeedIntent,
    bind_p2_b4_06_effect,
)
from quorune.semantic_runtime.context import SemanticNodeError
from tests.common import resolve_pinned_card_db


class _FakeSink:
    def __init__(self, cards: list[CardInstance], *, db: CardDatabase | None = None) -> None:
        self.db = db
        self._ref_seq = 0
        self.state = SimpleNamespace(
            cards={c.object_id: c for c in cards},
            annotations=[],
            events=[],
            continuous_effects=[],
            timestamp_sequence=1,
            turn_sequence=1,
            active_player="p1",
            turn_order=["p1", "p2"],
        )

    def _next_ref(self, prefix: str) -> str:
        self._ref_seq += 1
        return f"{prefix}-{self._ref_seq}"

    def _next_zone_timestamp(self) -> int:
        self.state.timestamp_sequence += 1
        return self.state.timestamp_sequence

    def _effective_card_data(self, card: CardInstance) -> dict:
        tl = ""
        if isinstance(card.annotations, dict):
            tl = str(card.annotations.get("type_line") or "")
        return {"type_line": tl}

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=len(self.state.events) + 1,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase="main",
                step="precombat_main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_card(
    object_id: str,
    ref: str,
    name: str,
    type_line: str,
    *,
    controller: str = "p1",
    zone: str = "battlefield",
    tapped: bool = False,
    counters: dict[str, int] | None = None,
    power: str = "2",
    toughness: str = "2",
    oracle_id: str = "00000000-0000-0000-0000-000000000001",
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        owner=controller,
        controller=controller,
        marked_damage=0,
        annotations={
            "type_line": type_line,
            "power": power,
            "toughness": toughness,
        },
        zone=zone,
    )
    card.tapped = tapped
    card.counters = dict(counters or {})
    card.phased_out = False
    return card


class TestP2Sb126(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_126(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_06.json"
        )
        raw_spec = json.loads(spec_path.read_text(encoding="utf-8"))
        for handler in raw_spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        handlers = load_p2_wire_spec_handlers()
        urge_matches = [h for h in handlers if URGE_TO_FEED_NAME in h.face_names]
        bio_matches = [h for h in handlers if BIOGENIC_UPGRADE_NAME in h.face_names]
        self.assertEqual(len(urge_matches), 1)
        self.assertEqual(len(bio_matches), 1)

        registry = default_semantic_choice_registry()
        for op in (
            URGE_TO_FEED_OP,
            URGE_TO_FEED_TAP_OP,
            BIOGENIC_UPGRADE_OP,
            BIOGENIC_UPGRADE_DIST_OP,
        ):
            self.assertIsNotNone(registry.handler_for_operation(op), f"Missing handler for {op}")

    def test_pinned_db_oracle_ids_p2_sb_126(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        urge = db.lookup(URGE_TO_FEED_NAME)
        bio = db.lookup(BIOGENIC_UPGRADE_NAME)
        self.assertEqual(urge.oracle_id, URGE_TO_FEED_ORACLE_ID)
        self.assertEqual(bio.oracle_id, BIOGENIC_UPGRADE_ORACLE_ID)

    def test_urge_to_feed_minus_3_and_tap_vampires_p2_sb_126(self) -> None:
        target = _make_card("o1", "c_target", "Hill Giant", "Creature — Giant", controller="p2", power="3", toughness="3")
        vamp1 = _make_card("o2", "c_vamp1", "Vampire Lacerator", "Creature — Vampire Warrior", controller="p1", power="2", toughness="2")
        vamp2 = _make_card("o3", "c_vamp2", "Tapped Vampire", "Creature — Vampire", controller="p1", tapped=True)
        non_vamp = _make_card("o4", "c_human", "Soldier", "Creature — Human Soldier", controller="p1")
        opp_vamp = _make_card("o5", "opp_vamp_ref", "Opp Vampire", "Creature — Vampire", controller="p2")
        sink = _FakeSink([target, vamp1, vamp2, non_vamp, opp_vamp])

        registry = default_semantic_choice_registry()
        step1 = registry.handler_for_operation(URGE_TO_FEED_OP)
        prep1 = step1.prepare(
            {"op": URGE_TO_FEED_OP, "p2_b4_06_version": 1, "_actor": "p1", "_source_ref": "s_urge"},
            sink,
        )
        self.assertIsNotNone(prep1.request)
        self.assertIsInstance(prep1.request.choice, ObjectChoice)
        comp1 = step1.complete(prep1.continuation_effect, {"target_ref": "c_target"}, sink)
        self.assertEqual(len(comp1.prepend_effects), 1)

        step2 = registry.handler_for_operation(URGE_TO_FEED_TAP_OP)
        prep2 = step2.prepare(dict(comp1.prepend_effects[0]), sink)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.legal_refs, ("c_vamp1",))

        with self.assertRaises(SemanticChoiceError):
            step2.complete(prep2.continuation_effect, {"vampire_refs": ["c_human"]}, sink)

        comp2 = step2.complete(prep2.continuation_effect, {"vampire_refs": ["c_vamp1"]}, sink)
        self.assertEqual(len(comp2.intents), 1)
        actor, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["tapped_vampires"], ["c_vamp1"])
        self.assertTrue(vamp1.tapped)
        self.assertEqual(vamp1.counters["+1/+1"], 1)
        self.assertEqual(len(sink.state.continuous_effects), 1)
        ce = sink.state.continuous_effects[0]
        self.assertEqual(ce.operations[0].value, (-3, -3))

    def test_urge_to_feed_self_target_toughness_3_vampire_survives_p2_sb_126(self) -> None:
        vamp = _make_card("o1", "c_vamp", "Bloodline Vampire", "Creature — Vampire", controller="p1", power="2", toughness="3")
        sink = _FakeSink([vamp])

        intent = UrgeToFeedIntent(
            actor="p1",
            source_ref="s_urge",
            target_ref="c_vamp",
            vampire_refs=("c_vamp",),
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["fizzled"])
        self.assertTrue(vamp.tapped)
        self.assertEqual(vamp.counters["+1/+1"], 1)
        self.assertEqual(len(sink.state.continuous_effects), 1)

    def test_urge_to_feed_illegal_target_fizzles_p2_sb_126(self) -> None:
        vamp = _make_card("o1", "c_vamp", "Vampire", "Creature — Vampire", controller="p1")
        dead = _make_card("o2", "c_dead", "Dead Creature", "Creature — Goblin", controller="p2", zone="graveyard")
        sink = _FakeSink([vamp, dead])

        intent = UrgeToFeedIntent(
            actor="p1",
            source_ref="s_urge",
            target_ref="c_dead",
            vampire_refs=("c_vamp",),
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["fizzled"])
        self.assertFalse(vamp.tapped)
        self.assertEqual(vamp.counters.get("+1/+1", 0), 0)
        self.assertEqual(len(sink.state.continuous_effects), 0)

    def test_urge_to_feed_no_vampires_auto_continues_p2_sb_126(self) -> None:
        target = _make_card("o1", "c_target", "Bear", "Creature — Bear", controller="p2")
        sink = _FakeSink([target])
        registry = default_semantic_choice_registry()
        step2 = registry.handler_for_operation(URGE_TO_FEED_TAP_OP)
        prep = step2.prepare(
            {
                "op": URGE_TO_FEED_TAP_OP,
                "p2_b4_06_version": 1,
                "_actor": "p1",
                "_source_ref": "s_urge",
                "_target_ref": "c_target",
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)

    def test_biogenic_upgrade_one_two_three_targets_p2_sb_126(self) -> None:
        c1 = _make_card("o1", "c1", "A", "Creature — Elf", counters={"+1/+1": 1})
        c2 = _make_card("o2", "c2", "B", "Creature — Elf", counters={"+1/+1": 2})
        c3 = _make_card("o3", "c3", "C", "Creature — Elf", counters={})
        sink = _FakeSink([c1, c2, c3])

        # 1 target: (1 + 3) * 2 = 8
        execute_creation_intent(sink, BiogenicUpgradeIntent("p1", "s_bio", (("c1", 3),)))
        self.assertEqual(c1.counters["+1/+1"], 8)

        # 2 targets via choice handler split (2, 1): c2: (2 + 2) * 2 = 8, c3: (0 + 1) * 2 = 2
        registry = default_semantic_choice_registry()
        step1 = registry.handler_for_operation(BIOGENIC_UPGRADE_OP)
        prep1 = step1.prepare(
            {"op": BIOGENIC_UPGRADE_OP, "p2_b4_06_version": 1, "_actor": "p1", "_source_ref": "s_bio"},
            sink,
        )
        comp1 = step1.complete(prep1.continuation_effect, {"target_refs": ["c2", "c3"]}, sink)
        self.assertEqual(len(comp1.prepend_effects), 1)

        step2 = registry.handler_for_operation(BIOGENIC_UPGRADE_DIST_OP)
        prep2 = step2.prepare(dict(comp1.prepend_effects[0]), sink)
        self.assertIsInstance(prep2.request.choice, ScalarChoice)
        self.assertEqual(
            prep2.request.choice.legal_values,
            (BIOGENIC_DIST_FIRST_2_SECOND_1, BIOGENIC_DIST_FIRST_1_SECOND_2),
        )
        comp2 = step2.complete(
            prep2.continuation_effect, {"split": BIOGENIC_DIST_FIRST_2_SECOND_1}, sink
        )
        execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(c2.counters["+1/+1"], 8)
        self.assertEqual(c3.counters["+1/+1"], 2)

        # 3 targets: (8+1)*2=18, (8+1)*2=18, (2+1)*2=6
        execute_creation_intent(
            sink,
            BiogenicUpgradeIntent("p1", "s_bio", (("c1", 1), ("c2", 1), ("c3", 1))),
        )
        self.assertEqual(c1.counters["+1/+1"], 18)
        self.assertEqual(c2.counters["+1/+1"], 18)
        self.assertEqual(c3.counters["+1/+1"], 6)

    def test_biogenic_upgrade_partial_illegal_and_all_illegal_p2_sb_126(self) -> None:
        legal = _make_card("o1", "c_legal", "Legal", "Creature — Elf", counters={"+1/+1": 1})
        illegal = _make_card("o2", "c_illegal", "Gone", "Creature — Elf", zone="graveyard", counters={})
        sink = _FakeSink([legal, illegal])

        # Counters allocated to c_illegal (2) are LOST, not given to c_legal (1).
        # c_legal: (1 + 1) * 2 = 4.
        _, details = execute_creation_intent(
            sink,
            BiogenicUpgradeIntent("p1", "s_bio", (("c_legal", 1), ("c_illegal", 2))),
        )
        self.assertFalse(details["fizzled"])
        self.assertEqual(legal.counters["+1/+1"], 4)
        self.assertEqual(details["skipped"], [{"target_ref": "c_illegal", "lost_counters": 2}])

        # All illegal -> fizzle
        _, fizz = execute_creation_intent(
            sink,
            BiogenicUpgradeIntent("p1", "s_bio", (("c_illegal", 3),)),
        )
        self.assertTrue(fizz["fizzled"])

    def test_biogenic_upgrade_invalid_distributions_p2_sb_126(self) -> None:
        c1 = _make_card("o1", "c1", "A", "Creature — Elf")
        c2 = _make_card("o2", "c2", "B", "Creature — Elf")
        sink = _FakeSink([c1, c2])

        with self.assertRaises(SemanticNodeError):
            execute_creation_intent(
                sink, BiogenicUpgradeIntent("p1", "s_bio", (("c1", 2), ("c2", 0)))
            )
        with self.assertRaises(SemanticNodeError):
            execute_creation_intent(
                sink, BiogenicUpgradeIntent("p1", "s_bio", (("c1", 1), ("c2", 1)))
            )

    def test_stack_binder_p2_sb_126(self) -> None:
        item_urge = StackItem(
            ref="stk_1",
            stack_id=1,
            label=URGE_TO_FEED_NAME,
            kind="spell",
            controller="p1",
        )
        item_urge.targets = ("c_t1",)
        bound_urge = bind_p2_b4_06_effect(
            None, item_urge, {"op": URGE_TO_FEED_OP, "p2_b4_06_version": 1}
        )
        self.assertEqual(bound_urge["_actor"], "p1")
        self.assertEqual(bound_urge["_source_ref"], "stk_1")
        self.assertEqual(bound_urge["_target_ref"], "c_t1")

        item_bio = StackItem(
            ref="stk_2",
            stack_id=2,
            label=BIOGENIC_UPGRADE_NAME,
            kind="spell",
            controller="p1",
        )
        item_bio.targets = ("c_t1", "c_t2")
        bound_bio = bind_p2_b4_06_effect(
            None, item_bio, {"op": BIOGENIC_UPGRADE_OP, "p2_b4_06_version": 1}
        )
        self.assertEqual(bound_bio["_target_refs"], ("c_t1", "c_t2"))


if __name__ == "__main__":
    unittest.main()
