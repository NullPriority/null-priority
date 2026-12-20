from __future__ import annotations

import unittest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.swamp_combat_discard_and_attacker_blocker_burn_freeze import (
    ArbalestEliteBurnFreezeChoiceHandler,
    SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_CHOICE_HANDLERS,
    SlaveringNullsCombatDiscardChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.swamp_combat_discard_and_attacker_blocker_burn_freeze import (
    ARBALEST_ELITE_CAPABILITY,
    ARBALEST_ELITE_DAMAGE,
    ARBALEST_ELITE_FREEZE_KEY,
    ARBALEST_ELITE_NAME,
    ARBALEST_ELITE_OP,
    ARBALEST_ELITE_STATS_KEY,
    ArbalestEliteBurnFreezeIntent,
    SLAVERING_NULLS_CAPABILITY,
    SLAVERING_NULLS_NAME,
    SLAVERING_NULLS_OP,
    SLAVERING_NULLS_STATS_KEY,
    SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_INTENT_TYPES,
    SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_OPS,
    SlaveringNullsCombatDiscardIntent,
    bind_swamp_combat_discard_and_attacker_blocker_burn_freeze_effect,
    controller_controls_swamp,
    execute_swamp_combat_discard_and_attacker_blocker_burn_freeze_intent,
    is_frozen_for_untap,
    resolve_arbalest_skip_untap_step,
    should_trigger_slavering_nulls,
)


def _find_card_db_path() -> Path:
    repo_root = Path(__file__).resolve().parents[1]
    candidates = [
        repo_root / "catalog" / "cards.sqlite3",
        repo_root.parents[1]
        / "Format-Readiness-20261215"
        / "candidate287"
        / "catalog"
        / "cards.sqlite3",
    ]
    for path in candidates:
        if path.exists():
            return path
    raise FileNotFoundError("Could not locate cards.sqlite3 for wire spec verification")


@dataclass
class _FakeCardRecord:
    name: str
    type_line: str
    oracle_id: str = ""
    mana_cost: str = ""
    mana_value: float | None = None
    keywords: tuple[str, ...] = ()
    colors: tuple[str, ...] = ()
    oracle_text: str = ""


class _FakeCardDB:
    def __init__(self, records: dict[str, _FakeCardRecord]) -> None:
        self._records = dict(records)

    def lookup(self, name: str) -> _FakeCardRecord | None:
        return self._records.get(name)

    def by_oracle_id(self, oracle_id: str) -> _FakeCardRecord | None:
        for rec in self._records.values():
            if rec.oracle_id == oracle_id:
                return rec
        return None


@dataclass
class _FakeCard:
    object_id: str
    ref: str
    owner: str
    controller: str
    printed_name: str
    zone: str = "battlefield"
    type_line: str = ""
    oracle_id: str = ""
    tapped: bool = False
    phased_out: bool = False
    marked_damage: int = 0
    attacking: bool = False
    blocking: bool = False
    entered_battlefield_turn_sequence: int = 1
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _FakePlayer:
    seat: str
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "hand": [],
            "graveyard": [],
            "exile": [],
            "library": [],
        }
    )
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class _FakeStackItem:
    stack_id: str
    ref: str
    kind: str
    controller: str
    label: str
    card_object_id: str
    source_object_id: str
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: dict[str, int] | None = None


@dataclass
class _FakeState:
    players: dict[str, _FakePlayer]
    cards: dict[str, _FakeCard]
    annotations: list[dict[str, Any]] = field(default_factory=list)
    combat: Any = None


class _FakeHost:
    def __init__(
        self,
        state: _FakeState,
        card_db: _FakeCardDB | None = None,
        type_overrides: dict[str, str] | None = None,
    ) -> None:
        self.state = state
        self.card_db = card_db or _FakeCardDB({})
        self._type_overrides = dict(type_overrides or {})
        self.events: list[tuple[str, str, str, dict[str, Any]]] = []

    def _effective_card_data(self, card: _FakeCard) -> dict[str, Any]:
        tl = self._type_overrides.get(card.object_id, card.type_line)
        return {"type_line": tl, "name": card.printed_name}

    def _log(
        self, actor: str, code: str, summary: str, details: dict[str, Any]
    ) -> None:
        self.events.append((actor, code, summary, details))


def _base_host(
    *,
    with_swamp: bool = True,
    swamp_type_line: str = "Basic Land — Swamp",
    swamp_phased_out: bool = False,
    opp_hand: tuple[str, ...] = ("card-a", "card-b"),
    attacker_present: bool = True,
    blocker_present: bool = True,
) -> _FakeHost:
    p1 = _FakePlayer(seat="p_active")
    p2 = _FakePlayer(seat="p_opp")
    cards: dict[str, _FakeCard] = {
        "nulls-1": _FakeCard(
            object_id="nulls-1",
            ref="nulls-1",
            owner="p_active",
            controller="p_active",
            printed_name=SLAVERING_NULLS_NAME,
            zone="battlefield",
            type_line="Creature — Goblin Zombie",
        ),
        "arb-1": _FakeCard(
            object_id="arb-1",
            ref="arb-1",
            owner="p_active",
            controller="p_active",
            printed_name=ARBALEST_ELITE_NAME,
            zone="battlefield",
            type_line="Creature — Human Archer",
            tapped=True,
            entered_battlefield_turn_sequence=2,
        ),
    }
    if with_swamp:
        cards["swamp-1"] = _FakeCard(
            object_id="swamp-1",
            ref="swamp-1",
            owner="p_active",
            controller="p_active",
            printed_name="Swamp",
            zone="battlefield",
            type_line=swamp_type_line,
            phased_out=swamp_phased_out,
        )
    for idx, cid in enumerate(opp_hand):
        cards[cid] = _FakeCard(
            object_id=cid,
            ref=cid,
            owner="p_opp",
            controller="p_opp",
            printed_name=f"Hand Card {idx}",
            zone="hand",
            type_line="Instant",
        )
        p2.zones["hand"].append(cid)
    if attacker_present:
        cards["atk-1"] = _FakeCard(
            object_id="atk-1",
            ref="atk-1",
            owner="p_opp",
            controller="p_opp",
            printed_name="Grizzly Bears",
            zone="battlefield",
            type_line="Creature — Bear",
            attacking=True,
        )
    if blocker_present:
        cards["blk-1"] = _FakeCard(
            object_id="blk-1",
            ref="blk-1",
            owner="p_opp",
            controller="p_opp",
            printed_name="Hill Giant",
            zone="battlefield",
            type_line="Creature — Giant",
            blocking=True,
        )
    cards["idle-1"] = _FakeCard(
        object_id="idle-1",
        ref="idle-1",
        owner="p_opp",
        controller="p_opp",
        printed_name="Watchful Bear",
        zone="battlefield",
        type_line="Creature — Bear",
    )
    state = _FakeState(players={"p_active": p1, "p_opp": p2}, cards=cards)
    return _FakeHost(state=state)


class SwampCombatDiscardAndAttackerBlockerBurnFreezeTests(unittest.TestCase):
    def test_swamp_combat_discard_and_burn_freeze_registry_and_exports_present(self) -> None:
        registry = SemanticChoiceRegistry(())
        for handler in SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_CHOICE_HANDLERS:
            registry.register(handler)
        self.assertIsNotNone(registry.handler_for_operation(SLAVERING_NULLS_OP))
        self.assertIsNotNone(registry.handler_for_operation(ARBALEST_ELITE_OP))
        self.assertEqual(
            SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_OPS,
            frozenset({SLAVERING_NULLS_OP, ARBALEST_ELITE_OP}),
        )
        self.assertEqual(
            len(SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_INTENT_TYPES),
            2,
        )

    def test_slavering_nulls_wire_spec_compiles_exact(self) -> None:
        db = CardDatabase(_find_card_db_path())
        rec = db.lookup(SLAVERING_NULLS_NAME)
        compiled = compile_oracle_card(rec)
        face = compiled.faces[0]
        self.assertEqual(len(face.nodes), 1)
        node = face.nodes[0]
        self.assertTrue(node.lowerable)
        self.assertIn(SLAVERING_NULLS_CAPABILITY, node.capability_dependencies)
        handlers = load_p2_wire_spec_handlers()
        matching = [h for h in handlers if SLAVERING_NULLS_NAME in h.face_names]
        self.assertEqual(len(matching), 1)

    def test_arbalest_elite_wire_spec_compiles_exact(self) -> None:
        db = CardDatabase(_find_card_db_path())
        rec = db.lookup(ARBALEST_ELITE_NAME)
        compiled = compile_oracle_card(rec)
        face = compiled.faces[0]
        self.assertEqual(len(face.nodes), 1)
        node = face.nodes[0]
        self.assertTrue(node.lowerable)
        self.assertIn(ARBALEST_ELITE_CAPABILITY, node.capability_dependencies)
        handlers = load_p2_wire_spec_handlers()
        matching = [h for h in handlers if ARBALEST_ELITE_NAME in h.face_names]
        self.assertEqual(len(matching), 1)

    def test_slavering_nulls_combat_damage_triggers_and_discards_chosen_card(self) -> None:
        host = _base_host(with_swamp=True)
        self.assertTrue(
            should_trigger_slavering_nulls(
                host,
                "p_active",
                is_combat_damage=True,
                target_kind="player",
                damaged_player="p_opp",
            )
        )
        item = _FakeStackItem(
            stack_id="stk-1",
            ref="stk-1",
            kind="triggered",
            controller="p_active",
            label=SLAVERING_NULLS_NAME,
            card_object_id="nulls-1",
            source_object_id="nulls-1",
            targets=("p_opp",),
            context={
                "damaged_player": "p_opp",
                "is_combat_damage": True,
                "target_kind": "player",
                "swamp_controlled_at_trigger": True,
            },
        )
        bound = bind_swamp_combat_discard_and_attacker_blocker_burn_freeze_effect(
            host, item, {"op": SLAVERING_NULLS_OP}
        )
        self.assertIsNotNone(bound)
        handler = SlaveringNullsCombatDiscardChoiceHandler()

        prep1 = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep1.request)
        comp1 = handler.complete(prep1.continuation_effect, {"may_discard": "yes"})
        self.assertEqual(len(comp1.prepend_effects), 1)

        prep2 = handler.prepare(host, item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        comp2 = handler.complete(prep2.continuation_effect, {"discard_ref": "card-b"})
        self.assertEqual(len(comp2.intents), 1)
        result = execute_swamp_combat_discard_and_attacker_blocker_burn_freeze_intent(
            host, comp2.intents[0]
        )
        self.assertEqual(result["discarded_ref"], "card-b")
        self.assertEqual(host.state.players["p_opp"].zones["hand"], ["card-a"])
        self.assertEqual(host.state.players["p_opp"].zones["graveyard"], ["card-b"])
        self.assertEqual(host.state.cards["card-b"].zone, "graveyard")
        self.assertEqual(
            len(host.state.players["p_active"].stats[SLAVERING_NULLS_STATS_KEY]), 1
        )

    def test_slavering_nulls_discard_choice_is_actor_private(self) -> None:
        host = _base_host(with_swamp=True)
        handler = SlaveringNullsCombatDiscardChoiceHandler()
        item = _FakeStackItem(
            stack_id="stk-priv",
            ref="stk-priv",
            kind="triggered",
            controller="p_active",
            label=SLAVERING_NULLS_NAME,
            card_object_id="nulls-1",
            source_object_id="nulls-1",
        )
        prep = handler.prepare(
            host,
            item,
            {
                "op": SLAVERING_NULLS_OP,
                "controller": "p_active",
                "source_ref": "nulls-1",
                "damaged_player": "p_opp",
                "may_discard": True,
            },
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        self.assertEqual(prep.request.public_context["choosing_player"], "p_opp")

    def test_slavering_nulls_controller_declines_and_empty_hand(self) -> None:
        host = _base_host(with_swamp=True)
        handler = SlaveringNullsCombatDiscardChoiceHandler()
        item = _FakeStackItem(
            stack_id="stk-2",
            ref="stk-2",
            kind="triggered",
            controller="p_active",
            label=SLAVERING_NULLS_NAME,
            card_object_id="nulls-1",
            source_object_id="nulls-1",
        )
        prep_decline = handler.prepare(
            host,
            item,
            {
                "op": SLAVERING_NULLS_OP,
                "controller": "p_active",
                "source_ref": "nulls-1",
                "damaged_player": "p_opp",
            },
        )
        comp = handler.complete(prep_decline.continuation_effect, {"may_discard": "no"})
        res = execute_swamp_combat_discard_and_attacker_blocker_burn_freeze_intent(
            host, comp.intents[0]
        )
        self.assertEqual(res["reason"], "controller_declined")
        self.assertEqual(host.state.players["p_opp"].zones["hand"], ["card-a", "card-b"])

        host_empty = _base_host(with_swamp=True, opp_hand=())
        prep_empty = handler.prepare(
            host_empty,
            item,
            {
                "op": SLAVERING_NULLS_OP,
                "controller": "p_active",
                "source_ref": "nulls-1",
                "damaged_player": "p_opp",
                "may_discard": True,
            },
        )
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)
        res_empty = execute_swamp_combat_discard_and_attacker_blocker_burn_freeze_intent(
            host_empty, prep_empty.preparation_intents[0]
        )
        self.assertEqual(res_empty["reason"], "empty_hand")

    def test_slavering_nulls_no_trigger_without_swamp_or_noncombat_damage(self) -> None:
        host_no_swamp = _base_host(with_swamp=False)
        self.assertFalse(
            should_trigger_slavering_nulls(
                host_no_swamp,
                "p_active",
                is_combat_damage=True,
                target_kind="player",
                damaged_player="p_opp",
            )
        )
        host_with_swamp = _base_host(with_swamp=True)
        self.assertFalse(
            should_trigger_slavering_nulls(
                host_with_swamp,
                "p_active",
                is_combat_damage=False,
                target_kind="player",
                damaged_player="p_opp",
            )
        )
        self.assertFalse(
            should_trigger_slavering_nulls(
                host_with_swamp,
                "p_active",
                is_combat_damage=True,
                target_kind="creature",
                damaged_player="p_opp",
            )
        )

    def test_slavering_nulls_intervening_if_fails_on_resolution_when_swamp_lost(self) -> None:
        host = _base_host(with_swamp=False)
        handler = SlaveringNullsCombatDiscardChoiceHandler()
        item = _FakeStackItem(
            stack_id="stk-if",
            ref="stk-if",
            kind="triggered",
            controller="p_active",
            label=SLAVERING_NULLS_NAME,
            card_object_id="nulls-1",
            source_object_id="nulls-1",
        )
        prep = handler.prepare(
            host,
            item,
            {
                "op": SLAVERING_NULLS_OP,
                "controller": "p_active",
                "source_ref": "nulls-1",
                "damaged_player": "p_opp",
                "swamp_controlled_at_trigger": True,
            },
        )
        self.assertIsNone(prep.request)
        self.assertEqual(
            prep.auto_continue.reason, "slavering_nulls_no_swamp_on_resolution"
        )
        res = execute_swamp_combat_discard_and_attacker_blocker_burn_freeze_intent(
            host, prep.preparation_intents[0]
        )
        self.assertFalse(res["swamp_on_resolution"])
        self.assertEqual(res["reason"], "no_swamp_on_resolution")
        self.assertEqual(host.state.players["p_opp"].zones["hand"], ["card-a", "card-b"])

    def test_slavering_nulls_nonbasic_swamp_and_phased_out_swamp(self) -> None:
        host_dual = _base_host(
            with_swamp=True, swamp_type_line="Land — Swamp Mountain"
        )
        self.assertTrue(controller_controls_swamp(host_dual, "p_active"))

        host_phased = _base_host(with_swamp=True, swamp_phased_out=True)
        self.assertFalse(controller_controls_swamp(host_phased, "p_active"))

    def test_slavering_nulls_rejects_illegal_discard_ref(self) -> None:
        host = _base_host(with_swamp=True)
        handler = SlaveringNullsCombatDiscardChoiceHandler()
        item = _FakeStackItem(
            stack_id="stk-bad",
            ref="stk-bad",
            kind="triggered",
            controller="p_active",
            label=SLAVERING_NULLS_NAME,
            card_object_id="nulls-1",
            source_object_id="nulls-1",
        )
        prep = handler.prepare(
            host,
            item,
            {
                "op": SLAVERING_NULLS_OP,
                "controller": "p_active",
                "source_ref": "nulls-1",
                "damaged_player": "p_opp",
                "may_discard": True,
            },
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"discard_ref": "idle-1"})
        with self.assertRaises(SemanticNodeError):
            execute_swamp_combat_discard_and_attacker_blocker_burn_freeze_intent(
                host,
                SlaveringNullsCombatDiscardIntent(
                    controller="p_active",
                    source_ref="nulls-1",
                    damaged_player="p_opp",
                    may_discard=True,
                    discard_ref="idle-1",
                ),
            )

    def test_arbalest_elite_deals_damage_to_attacker_and_blocks_next_untap(self) -> None:
        host = _base_host()
        item = _FakeStackItem(
            stack_id="stk-arb-1",
            ref="stk-arb-1",
            kind="activated",
            controller="p_active",
            label=ARBALEST_ELITE_NAME,
            card_object_id="arb-1",
            source_object_id="arb-1",
            targets=("atk-1",),
        )
        bound = bind_swamp_combat_discard_and_attacker_blocker_burn_freeze_effect(
            host, item, {"op": ARBALEST_ELITE_OP}
        )
        handler = ArbalestEliteBurnFreezeChoiceHandler()
        prep = handler.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        res = execute_swamp_combat_discard_and_attacker_blocker_burn_freeze_intent(
            host, prep.preparation_intents[0]
        )
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["damage_dealt"], ARBALEST_ELITE_DAMAGE)
        self.assertEqual(host.state.cards["atk-1"].marked_damage, 3)
        self.assertTrue(res["freeze_applied"])
        self.assertTrue(is_frozen_for_untap(host, "p_active", "arb-1"))

        untap_res = resolve_arbalest_skip_untap_step(host, "p_active")
        self.assertEqual(untap_res["prevented_refs"], ["arb-1"])
        self.assertFalse(is_frozen_for_untap(host, "p_active", "arb-1"))

    def test_arbalest_elite_deals_damage_to_blocker_and_unbinds_after_next_untap(self) -> None:
        host = _base_host()
        res = execute_swamp_combat_discard_and_attacker_blocker_burn_freeze_intent(
            host,
            ArbalestEliteBurnFreezeIntent(
                controller="p_active",
                source_ref="arb-1",
                target_ref="blk-1",
            ),
        )
        self.assertEqual(res["damage_dealt"], 3)
        self.assertEqual(host.state.cards["blk-1"].marked_damage, 3)
        first_untap = resolve_arbalest_skip_untap_step(host, "p_active")
        self.assertEqual(first_untap["prevented_refs"], ["arb-1"])
        second_untap = resolve_arbalest_skip_untap_step(host, "p_active")
        self.assertEqual(second_untap["prevented_refs"], [])

    def test_arbalest_elite_target_choice_is_public(self) -> None:
        host = _base_host()
        handler = ArbalestEliteBurnFreezeChoiceHandler()
        item = _FakeStackItem(
            stack_id="stk-arb-pub",
            ref="stk-arb-pub",
            kind="activated",
            controller="p_active",
            label=ARBALEST_ELITE_NAME,
            card_object_id="arb-1",
            source_object_id="arb-1",
        )
        prep = handler.prepare(
            host,
            item,
            {
                "op": ARBALEST_ELITE_OP,
                "controller": "p_active",
                "source_ref": "arb-1",
            },
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.visibility, "public")
        self.assertEqual(set(prep.request.choice.legal_refs), {"atk-1", "blk-1"})

    def test_arbalest_elite_fizzles_no_damage_no_freeze_when_target_illegal(self) -> None:
        host = _base_host()
        # Target removed from combat before resolution (CR 608.2b / ruling 9435).
        host.state.cards["atk-1"].attacking = False
        handler = ArbalestEliteBurnFreezeChoiceHandler()
        item = _FakeStackItem(
            stack_id="stk-arb-fiz",
            ref="stk-arb-fiz",
            kind="activated",
            controller="p_active",
            label=ARBALEST_ELITE_NAME,
            card_object_id="arb-1",
            source_object_id="arb-1",
            targets=("atk-1",),
        )
        bound = bind_swamp_combat_discard_and_attacker_blocker_burn_freeze_effect(
            host, item, {"op": ARBALEST_ELITE_OP}
        )
        prep = handler.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        self.assertEqual(
            prep.auto_continue.reason, "arbalest_elite_target_illegal_fizzle"
        )
        res = execute_swamp_combat_discard_and_attacker_blocker_burn_freeze_intent(
            host, prep.preparation_intents[0]
        )
        self.assertTrue(res["fizzled"])
        self.assertEqual(res["damage_dealt"], 0)
        self.assertFalse(res["freeze_applied"])
        self.assertEqual(host.state.cards["atk-1"].marked_damage, 0)
        self.assertFalse(is_frozen_for_untap(host, "p_active", "arb-1"))
        self.assertEqual(
            host.state.players["p_active"].stats.get(ARBALEST_ELITE_FREEZE_KEY, []),
            [],
        )
        self.assertEqual(
            len(host.state.players["p_active"].stats[ARBALEST_ELITE_STATS_KEY]), 1
        )

    def test_arbalest_elite_control_change_consumes_skip_untap_with_no_effect(self) -> None:
        host = _base_host()
        execute_swamp_combat_discard_and_attacker_blocker_burn_freeze_intent(
            host,
            ArbalestEliteBurnFreezeIntent(
                controller="p_active",
                source_ref="arb-1",
                target_ref="atk-1",
            ),
        )
        # Another player takes control before p_active's next untap step (ruling 9434).
        host.state.cards["arb-1"].controller = "p_opp"
        self.assertFalse(is_frozen_for_untap(host, "p_active", "arb-1"))
        untap_res = resolve_arbalest_skip_untap_step(host, "p_active")
        self.assertEqual(untap_res["prevented_refs"], [])
        self.assertEqual(untap_res["expired_refs"], ["arb-1"])

        # Even if p_active regains control later, the effect was consumed and won't apply.
        host.state.cards["arb-1"].controller = "p_active"
        self.assertFalse(is_frozen_for_untap(host, "p_active", "arb-1"))
        later_untap = resolve_arbalest_skip_untap_step(host, "p_active")
        self.assertEqual(later_untap["prevented_refs"], [])
        self.assertEqual(later_untap["expired_refs"], [])

    def test_arbalest_elite_rejects_noncombat_target_ref(self) -> None:
        host = _base_host()
        handler = ArbalestEliteBurnFreezeChoiceHandler()
        item = _FakeStackItem(
            stack_id="stk-arb-bad",
            ref="stk-arb-bad",
            kind="activated",
            controller="p_active",
            label=ARBALEST_ELITE_NAME,
            card_object_id="arb-1",
            source_object_id="arb-1",
        )
        prep = handler.prepare(
            host,
            item,
            {
                "op": ARBALEST_ELITE_OP,
                "controller": "p_active",
                "source_ref": "arb-1",
            },
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_ref": "idle-1"})


if __name__ == "__main__":
    unittest.main()
