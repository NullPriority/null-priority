"""Tests for Quiet Contemplation (noncreature-cast optional {1} tap-and-freeze)
and Ride Down (destroy blocking creature, grant trample until EOT to
declared-blocked attackers).
"""
from __future__ import annotations

import pathlib
import unittest
from dataclasses import dataclass, field
from typing import Any

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    DEFAULT_CAPABILITY_REGISTRY,
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.noncreature_tap_freeze_and_blocker_trample import (
    NONCREATURE_TAP_FREEZE_AND_BLOCKER_TRAMPLE_HANDLERS,
    QuietContemplationChoiceHandler,
    RideDownChoiceHandler,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.noncreature_tap_freeze_and_blocker_trample import (
    COMBAT_BLOCKER_ASSIGNMENTS_KEY,
    QUIET_CONTEMPLATION_CAPABILITY,
    QUIET_CONTEMPLATION_NAME,
    QUIET_CONTEMPLATION_OP,
    QUIET_CONTEMPLATION_ORACLE_ID,
    QUIET_CONTEMPLATION_STATS_KEY,
    RIDE_DOWN_CAPABILITY,
    RIDE_DOWN_NAME,
    RIDE_DOWN_OP,
    RIDE_DOWN_ORACLE_ID,
    RIDE_DOWN_STATS_KEY,
    QuietContemplationIntent,
    RideDownIntent,
    clear_end_of_turn_trample,
    consume_untap_freeze_for_permanent,
    execute_noncreature_tap_freeze_and_blocker_trample_effect,
    execute_quiet_contemplation_tap_freeze,
    execute_ride_down_destroy_blocker_grant_trample,
    has_active_untap_freeze,
    has_temporary_trample,
    is_noncreature_spell,
    legal_blocking_creature_refs,
    legal_opponent_creature_refs,
)

PINNED_CATALOG_DB = pathlib.Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)


@dataclass
class FakeCard:
    object_id: str
    name: str
    type_line: str
    controller: str
    owner: str = ""
    zone: str = "battlefield"
    tapped: bool = False
    blocking: bool = False
    blocking_refs: tuple[str, ...] = ()
    blocking_declared: bool = True
    entered_blocking: bool = False
    blocked: bool = False
    keywords: list[str] = field(default_factory=list)
    granted_keywords: list[str] = field(default_factory=list)
    temp_keywords: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.owner:
            self.owner = self.controller

    @property
    def ref(self) -> str:
        return self.object_id


@dataclass
class FakePlayerState:
    player_id: str
    mana_pool: dict[str, int] = field(default_factory=dict)
    battlefield: list[FakeCard] = field(default_factory=list)
    graveyard: list[FakeCard] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class FakeGameState:
    players: dict[str, FakePlayerState] = field(default_factory=dict)
    cards: dict[str, FakeCard] = field(default_factory=dict)
    stats: dict[str, Any] = field(default_factory=dict)

    def add_card(self, card: FakeCard) -> FakeCard:
        self.cards[card.object_id] = card
        pstate = self.players.get(card.controller)
        if pstate is not None:
            if card.zone == "battlefield" and card not in pstate.battlefield:
                pstate.battlefield.append(card)
            elif card.zone == "graveyard" and card not in pstate.graveyard:
                pstate.graveyard.append(card)
        return card


class FakeSink:
    def __init__(self, state: FakeGameState) -> None:
        self.state = state
        self.events: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.events.append((actor, code, summary, dict(details)))


@dataclass
class FakeStackItem:
    controller: str
    ref: str
    mana_spent_counts: dict[str, int] | None = None


def _make_state(
    player_ids: tuple[str, ...] = ("p1", "p2"),
    mana_pools: dict[str, dict[str, int]] | None = None,
) -> FakeGameState:
    state = FakeGameState()
    for pid in player_ids:
        pool = dict((mana_pools or {}).get(pid, {}))
        state.players[pid] = FakePlayerState(player_id=pid, mana_pool=pool)
    return state


class NoncreatureTapFreezeAndBlockerTrampleTests(unittest.TestCase):
    # ------------------------------------------------------------------
    # Compilation & registration checks
    # ------------------------------------------------------------------

    def test_handlers_register_cleanly_in_choice_registry(self) -> None:
        reg = SemanticChoiceRegistry(())
        for handler in NONCREATURE_TAP_FREEZE_AND_BLOCKER_TRAMPLE_HANDLERS:
            reg.register(handler)
        self.assertIsNotNone(reg.handler_for_operation(QUIET_CONTEMPLATION_OP))
        self.assertIsNotNone(reg.handler_for_operation(RIDE_DOWN_OP))

    def test_quiet_contemplation_compile_oracle_card(self) -> None:
        if not PINNED_CATALOG_DB.exists():
            self.skipTest("Pinned catalog DB not present")
        db = CardDatabase(str(PINNED_CATALOG_DB))
        rec = db.lookup(QUIET_CONTEMPLATION_NAME)
        self.assertIsNotNone(rec)
        self.assertEqual(rec.oracle_id, QUIET_CONTEMPLATION_ORACLE_ID)
        reg = CapabilityRegistry(read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY))
        ir = compile_oracle_card(rec, capability_registry=reg)
        self.assertEqual(len(ir.faces[0].nodes), 1)
        node = ir.faces[0].nodes[0]
        self.assertIn(QUIET_CONTEMPLATION_CAPABILITY, node.capability_dependencies)

    def test_ride_down_compile_oracle_card(self) -> None:
        if not PINNED_CATALOG_DB.exists():
            self.skipTest("Pinned catalog DB not present")
        db = CardDatabase(str(PINNED_CATALOG_DB))
        rec = db.lookup(RIDE_DOWN_NAME)
        self.assertIsNotNone(rec)
        self.assertEqual(rec.oracle_id, RIDE_DOWN_ORACLE_ID)
        reg = CapabilityRegistry(read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY))
        ir = compile_oracle_card(rec, capability_registry=reg)
        self.assertEqual(len(ir.faces[0].nodes), 1)
        node = ir.faces[0].nodes[0]
        self.assertIn(RIDE_DOWN_CAPABILITY, node.capability_dependencies)

    # ------------------------------------------------------------------
    # Quiet Contemplation
    # ------------------------------------------------------------------

    def test_is_noncreature_spell_classification(self) -> None:
        state = _make_state()
        instant = state.add_card(FakeCard("s1", "Opt", "Instant", "p1", zone="stack"))
        creature = state.add_card(FakeCard("s2", "Bear", "Creature — Bear", "p1", zone="stack"))
        artifact_creature = state.add_card(
            FakeCard("s3", "Walker", "Artifact Creature — Construct", "p1", zone="stack")
        )
        enchantment = state.add_card(FakeCard("s4", "Study", "Enchantment", "p1", zone="stack"))
        self.assertTrue(is_noncreature_spell(state, instant))
        self.assertTrue(is_noncreature_spell(state, enchantment))
        self.assertFalse(is_noncreature_spell(state, creature))
        self.assertFalse(is_noncreature_spell(state, artifact_creature))

    def test_quiet_contemplation_pay_taps_and_freezes_opponent_creature(self) -> None:
        state = _make_state(mana_pools={"p1": {"U": 2, "C": 1}})
        source = state.add_card(FakeCard("qc1", QUIET_CONTEMPLATION_NAME, "Enchantment", "p1"))
        target = state.add_card(FakeCard("c2", "Hill Giant", "Creature — Giant", "p2"))
        sink = FakeSink(state)
        handler = QuietContemplationChoiceHandler()
        item = FakeStackItem(controller="p1", ref=source.object_id)

        # Stage 1: choose target
        prep1 = handler.prepare(sink, item, {"op": QUIET_CONTEMPLATION_OP, "controller": "p1", "source_ref": source.object_id})
        self.assertIsInstance(prep1.request.choice, ObjectChoice)
        self.assertEqual(prep1.request.choice.legal_refs, ("c2",))
        comp1 = handler.complete(sink, item, prep1.continuation_effect, {"target_ref": "c2"})
        self.assertEqual(len(comp1.prepend_effects), 1)

        # Stage 2: decide whether to pay {1} on resolution (Ruling 3)
        prep2 = handler.prepare(sink, item, comp1.prepend_effects[0])
        self.assertIsInstance(prep2.request.choice, ScalarChoice)
        self.assertEqual(prep2.request.choice.legal_values, ("pay", "decline"))
        comp2 = handler.complete(sink, item, prep2.continuation_effect, {"pay_mana": "pay"})
        self.assertEqual(len(comp2.intents), 1)

        results = execute_noncreature_tap_freeze_and_blocker_trample_effect(
            sink, QUIET_CONTEMPLATION_OP, comp2.intents
        )
        self.assertTrue(results[0]["paid"])
        self.assertTrue(target.tapped)
        self.assertTrue(has_active_untap_freeze(state, "c2"))
        self.assertEqual(state.players["p1"].mana_pool, {"U": 2, "C": 0})
        self.assertTrue(consume_untap_freeze_for_permanent(state, "c2", "p2"))
        self.assertFalse(has_active_untap_freeze(state, "c2"))
        self.assertFalse(consume_untap_freeze_for_permanent(state, "c2", "p2"))

    def test_quiet_contemplation_can_target_already_tapped_creature(self) -> None:
        # Scryfall ruling 2: already-tapped creatures are legal targets and still freeze.
        state = _make_state(mana_pools={"p1": {"C": 1}})
        source = state.add_card(FakeCard("qc1", QUIET_CONTEMPLATION_NAME, "Enchantment", "p1"))
        target = state.add_card(FakeCard("c2", "Tapped Bear", "Creature — Bear", "p2", tapped=True))
        sink = FakeSink(state)

        self.assertIn("c2", legal_opponent_creature_refs(sink, "p1"))
        res = execute_quiet_contemplation_tap_freeze(
            sink,
            QuietContemplationIntent(
                controller="p1",
                source_ref=source.object_id,
                target_ref=target.object_id,
                pay_mana=True,
            ),
        )
        self.assertTrue(res["was_already_tapped"])
        self.assertTrue(res["frozen"])
        self.assertTrue(target.tapped)
        self.assertTrue(has_active_untap_freeze(state, "c2"))

    def test_quiet_contemplation_freeze_tracks_creature_across_controller_change(self) -> None:
        # Scryfall ruling 1: lock tracks the creature object, NOT its controller.
        state = _make_state(mana_pools={"p1": {"C": 1}})
        source = state.add_card(FakeCard("qc1", QUIET_CONTEMPLATION_NAME, "Enchantment", "p1"))
        target = state.add_card(FakeCard("c2", "Stealable", "Creature — Rogue", "p2"))
        sink = FakeSink(state)

        execute_quiet_contemplation_tap_freeze(
            sink,
            QuietContemplationIntent(
                controller="p1",
                source_ref=source.object_id,
                target_ref="c2",
                pay_mana=True,
            ),
        )
        # Creature changes controller from p2 to p1 before p2's next untap step.
        target.controller = "p1"
        self.assertTrue(has_active_untap_freeze(state, "c2"))
        # Consumed on its NEW controller's (p1's) next untap step.
        self.assertTrue(consume_untap_freeze_for_permanent(state, "c2", "p1"))
        self.assertFalse(has_active_untap_freeze(state, "c2"))
        locks = state.stats["untap_freeze_locks"]
        self.assertEqual(locks[0]["controller_at_resolution"], "p2")
        self.assertEqual(locks[0]["consumed_during_controller_untap"], "p1")

    def test_quiet_contemplation_decline_and_insufficient_mana_fail_closed(self) -> None:
        state = _make_state(mana_pools={"p1": {}})
        source = state.add_card(FakeCard("qc1", QUIET_CONTEMPLATION_NAME, "Enchantment", "p1"))
        target = state.add_card(FakeCard("c2", "Bear", "Creature — Bear", "p2"))
        sink = FakeSink(state)
        handler = QuietContemplationChoiceHandler()
        item = FakeStackItem(controller="p1", ref=source.object_id)

        # With empty mana pool, only 'decline' is offered.
        prep = handler.prepare(
            sink,
            item,
            {"op": QUIET_CONTEMPLATION_OP, "controller": "p1", "source_ref": "qc1", "target_ref": "c2"},
        )
        self.assertEqual(prep.request.choice.legal_values, ("decline",))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, {"pay_mana": "pay"})

        comp = handler.complete(sink, item, prep.continuation_effect, {"pay_mana": "decline"})
        res = execute_quiet_contemplation_tap_freeze(sink, comp.intents[0])
        self.assertFalse(res["paid"])
        self.assertFalse(target.tapped)
        self.assertFalse(has_active_untap_freeze(state, "c2"))

        # Runtime execute also fails closed if forced pay_mana=True without mana.
        with self.assertRaises(SemanticNodeError):
            execute_quiet_contemplation_tap_freeze(
                sink,
                QuietContemplationIntent(
                    controller="p1", source_ref="qc1", target_ref="c2", pay_mana=True
                ),
            )

    def test_quiet_contemplation_rejects_own_creature_and_fizzles_illegal_target(self) -> None:
        state = _make_state(mana_pools={"p1": {"C": 1}})
        state.add_card(FakeCard("qc1", QUIET_CONTEMPLATION_NAME, "Enchantment", "p1"))
        state.add_card(FakeCard("own1", "Own Bear", "Creature — Bear", "p1"))
        target = state.add_card(FakeCard("opp1", "Opp Bear", "Creature — Bear", "p2"))
        sink = FakeSink(state)
        handler = QuietContemplationChoiceHandler()
        item = FakeStackItem(controller="p1", ref="qc1")

        self.assertEqual(legal_opponent_creature_refs(sink, "p1"), ("opp1",))
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                sink,
                item,
                {"op": QUIET_CONTEMPLATION_OP, "controller": "p1", "source_ref": "qc1", "target_ref": "own1", "pay_mana": True},
            )

        # Target leaves battlefield before resolution -> fizzles without spending mana.
        target.zone = "graveyard"
        res = execute_quiet_contemplation_tap_freeze(
            sink,
            QuietContemplationIntent(
                controller="p1", source_ref="qc1", target_ref="opp1", pay_mana=True
            ),
        )
        self.assertTrue(res["fizzled"])
        self.assertEqual(state.players["p1"].mana_pool, {"C": 1})

    def test_quiet_contemplation_targets_any_opponent_creature_multiplayer(self) -> None:
        state = _make_state(player_ids=("p1", "p2", "p3"), mana_pools={"p1": {"C": 1}})
        state.add_card(FakeCard("qc1", QUIET_CONTEMPLATION_NAME, "Enchantment", "p1"))
        state.add_card(FakeCard("c1", "Self", "Creature — Elf", "p1"))
        state.add_card(FakeCard("c2", "P2 Creature", "Creature — Elf", "p2"))
        state.add_card(FakeCard("c3", "P3 Creature", "Creature — Elf", "p3"))
        self.assertEqual(legal_opponent_creature_refs(state, "p1"), ("c2", "c3"))

    def test_quiet_contemplation_choice_request_public_context(self) -> None:
        state = _make_state(mana_pools={"p1": {"C": 1}})
        state.add_card(FakeCard("qc1", QUIET_CONTEMPLATION_NAME, "Enchantment", "p1"))
        state.add_card(FakeCard("c2", "Opp", "Creature — Bear", "p2"))
        handler = QuietContemplationChoiceHandler()
        prep = handler.prepare(
            state, FakeStackItem("p1", "qc1"), {"op": QUIET_CONTEMPLATION_OP, "controller": "p1", "source_ref": "qc1"}
        )
        self.assertEqual(prep.request.simultaneous_actors, ("p1",))
        self.assertEqual(prep.request.public_context["card"], QUIET_CONTEMPLATION_NAME)

    def test_quiet_contemplation_deterministic_mana_spend_replay(self) -> None:
        def run_once() -> dict[str, Any]:
            st = _make_state(mana_pools={"p1": {"G": 1, "C": 1, "U": 1}})
            st.add_card(FakeCard("qc1", QUIET_CONTEMPLATION_NAME, "Enchantment", "p1"))
            st.add_card(FakeCard("c2", "Opp", "Creature — Bear", "p2"))
            sk = FakeSink(st)
            res = execute_quiet_contemplation_tap_freeze(
                sk,
                QuietContemplationIntent("p1", "qc1", "c2", pay_mana=True),
            )
            return {"res": res, "pool": st.players["p1"].mana_pool}

        self.assertEqual(run_once(), run_once())

    # ------------------------------------------------------------------
    # Ride Down
    # ------------------------------------------------------------------

    def test_ride_down_destroys_blocker_grants_trample_and_keeps_blocked(self) -> None:
        state = _make_state()
        attacker = state.add_card(FakeCard("a1", "Titan", "Creature — Giant", "p1", blocked=True))
        blocker = state.add_card(
            FakeCard("b1", "Wall", "Creature — Wall", "p2", blocking=True, blocking_refs=("a1",), blocking_declared=True)
        )
        state.stats[COMBAT_BLOCKER_ASSIGNMENTS_KEY] = [
            {"blocker_ref": "b1", "attacker_refs": ["a1"], "declared": True, "active": True}
        ]
        sink = FakeSink(state)
        handler = RideDownChoiceHandler()
        item = FakeStackItem("p1", "rd1")

        prep = handler.prepare(sink, item, {"op": RIDE_DOWN_OP, "controller": "p1", "source_ref": "rd1"})
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, ("b1",))
        comp = handler.complete(sink, item, prep.continuation_effect, {"target_ref": "b1"})
        res = execute_ride_down_destroy_blocker_grant_trample(sink, comp.intents[0])

        self.assertTrue(res["destroyed"])
        self.assertEqual(blocker.zone, "graveyard")
        self.assertIn(blocker, state.players["p2"].graveyard)
        self.assertTrue(has_temporary_trample(state, "a1"))
        self.assertIn("trample", attacker.granted_keywords)
        # Rulings 3 & 4: attacker REMAINS blocked!
        self.assertTrue(attacker.blocked)
        self.assertTrue(res["attackers_remain_blocked"])

    def test_ride_down_entered_blocking_destroys_without_granting_trample(self) -> None:
        # Scryfall rulings 1 & 2: not declared as a blocker -> destroyed, no trample granted.
        state = _make_state()
        attacker = state.add_card(FakeCard("a1", "Titan", "Creature — Giant", "p1", blocked=True))
        blocker = state.add_card(
            FakeCard(
                "b1",
                "Surprise Blocker",
                "Creature — Spirit",
                "p2",
                blocking=True,
                blocking_refs=("a1",),
                blocking_declared=False,
                entered_blocking=True,
            )
        )
        state.stats[COMBAT_BLOCKER_ASSIGNMENTS_KEY] = [
            {
                "blocker_ref": "b1",
                "attacker_refs": ["a1"],
                "declared": False,
                "entered_blocking": True,
                "active": True,
            }
        ]
        sink = FakeSink(state)
        res = execute_ride_down_destroy_blocker_grant_trample(
            sink, RideDownIntent("p1", "rd1", "b1")
        )
        self.assertTrue(res["destroyed"])
        self.assertEqual(blocker.zone, "graveyard")
        self.assertFalse(res["was_declared_blocker"])
        self.assertEqual(res["trample_granted_refs"], ())
        self.assertFalse(has_temporary_trample(state, "a1"))
        self.assertTrue(attacker.blocked)

    def test_ride_down_indestructible_blocker_still_grants_trample(self) -> None:
        state = _make_state()
        attacker = state.add_card(FakeCard("a1", "Titan", "Creature — Giant", "p1", blocked=True))
        blocker = state.add_card(
            FakeCard(
                "b1",
                "Indestructible Guard",
                "Creature — Knight",
                "p2",
                blocking=True,
                blocking_refs=("a1",),
                keywords=["indestructible"],
            )
        )
        sink = FakeSink(state)
        res = execute_ride_down_destroy_blocker_grant_trample(
            sink, RideDownIntent("p1", "rd1", "b1")
        )
        self.assertFalse(res["destroyed"])
        self.assertEqual(blocker.zone, "battlefield")
        self.assertTrue(has_temporary_trample(state, "a1"))
        self.assertTrue(attacker.blocked)

    def test_ride_down_clear_end_of_turn_trample(self) -> None:
        state = _make_state()
        attacker = state.add_card(FakeCard("a1", "Titan", "Creature — Giant", "p1", blocked=True))
        state.add_card(FakeCard("b1", "Wall", "Creature — Wall", "p2", blocking=True, blocking_refs=("a1",)))
        sink = FakeSink(state)
        execute_ride_down_destroy_blocker_grant_trample(sink, RideDownIntent("p1", "rd1", "b1"))
        self.assertTrue(has_temporary_trample(state, "a1"))
        removed = clear_end_of_turn_trample(state)
        self.assertEqual(removed, 1)
        self.assertFalse(has_temporary_trample(state, "a1"))
        self.assertNotIn("trample", attacker.granted_keywords)

    def test_ride_down_rejects_non_blocking_creature_and_fizzles_when_removed(self) -> None:
        state = _make_state()
        state.add_card(FakeCard("n1", "Idle", "Creature — Bear", "p2", blocking=False))
        blocker = state.add_card(FakeCard("b1", "Wall", "Creature — Wall", "p2", blocking=True))
        sink = FakeSink(state)
        handler = RideDownChoiceHandler()
        item = FakeStackItem("p1", "rd1")

        self.assertEqual(legal_blocking_creature_refs(sink), ("b1",))
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(sink, item, {"op": RIDE_DOWN_OP, "controller": "p1", "source_ref": "rd1", "target_ref": "n1"})

        blocker.zone = "exile"
        res = execute_ride_down_destroy_blocker_grant_trample(sink, RideDownIntent("p1", "rd1", "b1"))
        self.assertTrue(res["fizzled"])
        self.assertFalse(res["destroyed"])

    def test_ride_down_multiplayer_attackers_remain_blocked(self) -> None:
        state = _make_state(player_ids=("p1", "p2", "p3"))
        a1 = state.add_card(FakeCard("a1", "Attacker 1", "Creature — Beast", "p1", blocked=True))
        a2 = state.add_card(FakeCard("a2", "Attacker 2", "Creature — Beast", "p1", blocked=True))
        state.add_card(
            FakeCard("b1", "Multi-Blocker", "Creature — Guardian", "p2", blocking=True, blocking_refs=("a1", "a2"))
        )
        sink = FakeSink(state)
        res = execute_ride_down_destroy_blocker_grant_trample(sink, RideDownIntent("p1", "rd1", "b1"))
        self.assertEqual(res["trample_granted_refs"], ("a1", "a2"))
        self.assertTrue(a1.blocked and a2.blocked)
        self.assertTrue(has_temporary_trample(state, "a1"))
        self.assertTrue(has_temporary_trample(state, "a2"))

    def test_ride_down_choice_request_public_context(self) -> None:
        state = _make_state()
        state.add_card(FakeCard("b1", "Wall", "Creature — Wall", "p2", blocking=True))
        handler = RideDownChoiceHandler()
        prep = handler.prepare(state, FakeStackItem("p1", "rd1"), {"op": RIDE_DOWN_OP, "controller": "p1", "source_ref": "rd1"})
        self.assertEqual(prep.request.public_context["card"], RIDE_DOWN_NAME)
        self.assertEqual(prep.request.simultaneous_actors, ("p1",))

    def test_ride_down_deterministic_replay_and_audit_record(self) -> None:
        def run_once() -> dict[str, Any]:
            st = _make_state()
            st.add_card(FakeCard("a1", "Titan", "Creature — Giant", "p1", blocked=True))
            st.add_card(FakeCard("b1", "Wall", "Creature — Wall", "p2", blocking=True, blocking_refs=("a1",)))
            sk = FakeSink(st)
            res = execute_ride_down_destroy_blocker_grant_trample(sk, RideDownIntent("p1", "rd1", "b1"))
            return {"res": res, "audit": st.players["p1"].stats[RIDE_DOWN_STATS_KEY]}

        self.assertEqual(run_once(), run_once())

    def test_ride_down_no_legal_blockers_auto_continues_fizzled(self) -> None:
        state = _make_state()
        handler = RideDownChoiceHandler()
        prep = handler.prepare(state, FakeStackItem("p1", "rd1"), {"op": RIDE_DOWN_OP, "controller": "p1", "source_ref": "rd1"})
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertTrue(prep.preparation_intents[0].fizzled)


if __name__ == "__main__":
    unittest.main()
