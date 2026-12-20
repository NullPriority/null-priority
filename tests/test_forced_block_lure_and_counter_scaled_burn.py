"""Tests for Avalanche Tusker and Bring Low semantic runtime, choice
handlers, and wire specs.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.forced_block_lure_and_counter_scaled_burn import (
    AvalancheTuskerChoiceHandler,
    BringLowChoiceHandler,
    FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_CHOICE_HANDLERS,
    register_forced_block_lure_and_counter_scaled_burn_choices,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.forced_block_lure_and_counter_scaled_burn import (
    AVALANCHE_TUSKER_CAPABILITY,
    AVALANCHE_TUSKER_EVENT,
    AVALANCHE_TUSKER_NAME,
    AVALANCHE_TUSKER_OP,
    AVALANCHE_TUSKER_ORACLE_ID,
    BRING_LOW_BASE_DAMAGE,
    BRING_LOW_CAPABILITY,
    BRING_LOW_COUNTER_DAMAGE,
    BRING_LOW_EVENT,
    BRING_LOW_NAME,
    BRING_LOW_OP,
    BRING_LOW_ORACLE_ID,
    AvalancheTuskerIntent,
    BringLowIntent,
    bind_forced_block_lure_and_counter_scaled_burn_effect,
    bring_low_damage_for,
    evaluate_forced_block_declaration,
    execute_forced_block_lure_and_counter_scaled_burn_intent,
    forced_block_requirements_for_combat,
    plus_one_counter_count,
)


class _FakeHost:
    def __init__(
        self,
        state: GameState,
        active_seats: tuple[str, ...] | None = None,
    ) -> None:
        self.state = state
        self.active_seats = (
            active_seats if active_seats is not None else tuple(state.turn_order)
        )
        self.events: list[dict[str, Any]] = []

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.events.append(
            {
                "actor": actor,
                "code": code,
                "summary": summary,
                "details": dict(details or {}),
            }
        )


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2", "p3"),
    *,
    life: int = 40,
    turn_number: int = 1,
) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True, life=life)
        for seat in seats
    }
    state = GameState(
        game_id="test-forced-block-lure-counter-burn",
        config=GameConfig(),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = seats[0]
    state.turn_sequence = turn_number
    state.phase = "combat"
    state.step = "declare_attackers"
    return state


def _add_card(
    state: GameState,
    ref: str,
    name: str,
    *,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Beast",
    oracle_id: str = "",
    tapped: bool = False,
    phased_out: bool = False,
    keywords: tuple[str, ...] = (),
    colors: tuple[str, ...] = (),
    counters: dict[str, int] | None = None,
    marked_damage: int = 0,
    annotations: dict[str, Any] | None = None,
) -> CardInstance:
    ann: dict[str, Any] = {
        "type_line": type_line,
        "keywords": list(keywords),
        "colors": list(colors),
    }
    if annotations:
        ann.update(annotations)
    card = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=oracle_id or f"oid-{ref}",
        printed_name=name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
        tapped=tapped,
        phased_out=phased_out,
        counters=dict(counters or {}),
        marked_damage=marked_damage,
        annotations=ann,
    )
    state.cards[ref] = card
    return card


def _make_stack_item(
    ref: str,
    controller: str,
    *,
    targets: tuple[str, ...] = (),
    context: dict[str, Any] | None = None,
) -> StackItem:
    return StackItem(
        stack_id=f"stack-{ref}",
        ref=ref,
        kind="triggered_ability",
        controller=controller,
        label=ref,
        card_object_id=ref,
        source_object_id=ref,
        targets=targets,
        context=context or {},
        mana_spent_counts=None,
    )


class ForcedBlockLureAndCounterScaledBurnTests(unittest.TestCase):
    def test_wire_specs_and_registry_registration(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "forced_block_lure_and_counter_scaled_burn.json"
        )
        doc = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(doc["schema_version"], 1)
        by_name = {h["card_name"]: h for h in doc["handlers"]}
        self.assertIn(AVALANCHE_TUSKER_NAME, by_name)
        self.assertIn(BRING_LOW_NAME, by_name)
        self.assertEqual(
            by_name[AVALANCHE_TUSKER_NAME]["nodes"][0]["capability_deps"],
            [AVALANCHE_TUSKER_CAPABILITY],
        )
        self.assertEqual(
            by_name[BRING_LOW_NAME]["nodes"][0]["capability_deps"],
            [BRING_LOW_CAPABILITY],
        )

        reg = SemanticChoiceRegistry(())
        register_forced_block_lure_and_counter_scaled_burn_choices(reg)
        self.assertEqual(
            len(FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_CHOICE_HANDLERS), 2
        )
        self.assertIsNotNone(reg.handler_for_operation(AVALANCHE_TUSKER_OP))
        self.assertIsNotNone(reg.handler_for_operation(BRING_LOW_OP))

    # ------------------------------------------------------------------
    # Avalanche Tusker tests
    # ------------------------------------------------------------------

    def test_avalanche_tusker_forces_block_requirement(self) -> None:
        state = _make_state(("p1", "p2"))
        _add_card(
            state,
            "tusker",
            AVALANCHE_TUSKER_NAME,
            owner="p1",
            type_line="Creature — Elephant Warrior",
            oracle_id=AVALANCHE_TUSKER_ORACLE_ID,
            colors=("green", "blue", "red"),
        )
        _add_card(state, "bear", "Grizzly Bears", owner="p2", type_line="Creature — Bear")
        host = _FakeHost(state)
        handler = AvalancheTuskerChoiceHandler()
        item = _make_stack_item("tusker", "p1")

        prep = handler.prepare(
            host,
            item,
            {
                "op": AVALANCHE_TUSKER_OP,
                "controller": "p1",
                "source_ref": "tusker",
                "turn_sequence": 1,
                "combat_id": "t1-c1",
            },
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("bear",))

        comp = handler.complete(
            host,
            prep.request,
            prep.continuation_effect,
            {"target_creature_ref": "bear"},
        )
        self.assertEqual(len(comp.intents), 1)
        result = execute_forced_block_lure_and_counter_scaled_burn_intent(
            host, comp.intents[0]
        )
        self.assertTrue(result["resolved"])
        self.assertTrue(result["requirement_applied"])
        self.assertEqual(host.events[-1]["code"], AVALANCHE_TUSKER_EVENT)

        reqs = forced_block_requirements_for_combat(
            host, turn_sequence=1, combat_id="t1-c1"
        )
        self.assertEqual(len(reqs), 1)
        self.assertEqual(reqs[0]["attacker_ref"], "tusker")
        self.assertEqual(reqs[0]["blocker_ref"], "bear")

        eval_missing = evaluate_forced_block_declaration(
            host,
            attacker_ref="tusker",
            blocker_ref="bear",
            defending_player="p2",
            declared_blockers_map={},
            turn_sequence=1,
            combat_id="t1-c1",
        )
        self.assertTrue(eval_missing["must_block"])
        self.assertFalse(eval_missing["satisfied"])

        eval_ok = evaluate_forced_block_declaration(
            host,
            attacker_ref="tusker",
            blocker_ref="bear",
            defending_player="p2",
            declared_blockers_map={"bear": ("tusker",)},
            turn_sequence=1,
            combat_id="t1-c1",
        )
        self.assertTrue(eval_ok["must_block"])
        self.assertTrue(eval_ok["satisfied"])

    def test_avalanche_tusker_rejects_illegal_choice_and_fizzles_on_resolution(
        self,
    ) -> None:
        state = _make_state(("p1", "p2"))
        _add_card(
            state,
            "tusker",
            AVALANCHE_TUSKER_NAME,
            owner="p1",
            type_line="Creature — Elephant Warrior",
            oracle_id=AVALANCHE_TUSKER_ORACLE_ID,
            colors=("green", "blue", "red"),
        )
        _add_card(state, "bear", "Grizzly Bears", owner="p2", type_line="Creature — Bear")
        _add_card(
            state,
            "hex",
            "Hexproof Elf",
            owner="p2",
            type_line="Creature — Elf",
            keywords=("hexproof",),
        )
        host = _FakeHost(state)
        handler = AvalancheTuskerChoiceHandler()
        item = _make_stack_item("tusker", "p1")

        prep = handler.prepare(
            host,
            item,
            {
                "op": AVALANCHE_TUSKER_OP,
                "controller": "p1",
                "source_ref": "tusker",
                "defending_player": "p2",
            },
        )
        self.assertEqual(prep.request.choice.legal_refs, ("bear",))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host,
                prep.request,
                prep.continuation_effect,
                {"target_creature_ref": "hex"},
            )

        # Target leaves battlefield before resolution -> fizzles cleanly.
        state.cards["bear"].zone = "graveyard"
        res = execute_forced_block_lure_and_counter_scaled_burn_intent(
            host,
            AvalancheTuskerIntent(
                controller="p1",
                source_ref="tusker",
                defending_player="p2",
                target_creature_ref="bear",
                turn_sequence=1,
                combat_id="t1-c1",
            ),
        )
        self.assertFalse(res["resolved"])
        self.assertFalse(res["requirement_applied"])
        self.assertEqual(res["reason"], "target_no_longer_legal")

    def test_avalanche_tusker_respects_ruling_exceptions(self) -> None:
        state = _make_state(("p1", "p2"))
        tusker = _add_card(
            state,
            "tusker",
            AVALANCHE_TUSKER_NAME,
            owner="p1",
            type_line="Creature — Elephant Warrior",
            oracle_id=AVALANCHE_TUSKER_ORACLE_ID,
            colors=("green", "blue", "red"),
        )
        blocker = _add_card(
            state, "bear", "Grizzly Bears", owner="p2", type_line="Creature — Bear"
        )
        host = _FakeHost(state)

        execute_forced_block_lure_and_counter_scaled_burn_intent(
            host,
            AvalancheTuskerIntent(
                controller="p1",
                source_ref="tusker",
                defending_player="p2",
                target_creature_ref="bear",
                turn_sequence=2,
                combat_id="t2-c1",
            ),
        )

        # Ruling 1a: tapped creature does not have to block.
        blocker.tapped = True
        ev_tapped = evaluate_forced_block_declaration(
            host,
            attacker_ref="tusker",
            blocker_ref="bear",
            defending_player="p2",
            declared_blockers_map={},
            turn_sequence=2,
            combat_id="t2-c1",
        )
        self.assertFalse(ev_tapped["must_block"])
        self.assertEqual(ev_tapped["reason"], "blocker_tapped")

        # Ruling 1b: can't block restriction.
        blocker.tapped = False
        blocker.annotations["cant_block"] = True
        ev_cant = evaluate_forced_block_declaration(
            host,
            attacker_ref="tusker",
            blocker_ref="bear",
            defending_player="p2",
            declared_blockers_map={},
            turn_sequence=2,
            combat_id="t2-c1",
        )
        self.assertFalse(ev_cant["must_block"])
        self.assertEqual(ev_cant["reason"], "blocker_cant_block")

        # Ruling 1c: unpaid optional blocking cost.
        blocker.annotations["cant_block"] = False
        blocker.annotations["block_cost"] = "{1}"
        blocker.annotations["block_cost_paid"] = False
        ev_cost = evaluate_forced_block_declaration(
            host,
            attacker_ref="tusker",
            blocker_ref="bear",
            defending_player="p2",
            declared_blockers_map={},
            turn_sequence=2,
            combat_id="t2-c1",
        )
        self.assertFalse(ev_cost["must_block"])
        self.assertEqual(ev_cost["reason"], "block_cost_unpaid")

        # Ruling 2: attacker gains flying -> blocker can't block Tusker, free to block another or none.
        blocker.annotations["block_cost"] = None
        tusker.annotations["keywords"] = ["flying"]
        ev_evasion = evaluate_forced_block_declaration(
            host,
            attacker_ref="tusker",
            blocker_ref="bear",
            defending_player="p2",
            declared_blockers_map={},
            turn_sequence=2,
            combat_id="t2-c1",
        )
        self.assertFalse(ev_evasion["must_block"])
        self.assertEqual(ev_evasion["reason"], "attacker_has_flying")

    def test_avalanche_tusker_multiplayer_defending_player_selection(self) -> None:
        state = _make_state(("p1", "p2", "p3"))
        _add_card(
            state,
            "tusker",
            AVALANCHE_TUSKER_NAME,
            owner="p1",
            type_line="Creature — Elephant Warrior",
            colors=("green", "blue", "red"),
        )
        _add_card(state, "c2", "Bear Two", owner="p2", type_line="Creature — Bear")
        _add_card(state, "c3", "Bear Three", owner="p3", type_line="Creature — Bear")
        host = _FakeHost(state)
        handler = AvalancheTuskerChoiceHandler()
        item = _make_stack_item("tusker", "p1")

        prep1 = handler.prepare(
            host,
            item,
            {
                "op": AVALANCHE_TUSKER_OP,
                "controller": "p1",
                "source_ref": "tusker",
            },
        )
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.legal_values, ("p2", "p3"))

        comp1 = handler.complete(
            host,
            prep1.request,
            prep1.continuation_effect,
            {"defending_player": "p3"},
        )
        self.assertEqual(len(comp1.prepend_effects), 1)
        prep2 = handler.prepare(host, item, comp1.prepend_effects[0])
        self.assertEqual(prep2.request.choice.legal_refs, ("c3",))

    def test_avalanche_tusker_public_context_has_no_hidden_info(self) -> None:
        state = _make_state(("p1", "p2"))
        _add_card(
            state,
            "tusker",
            AVALANCHE_TUSKER_NAME,
            owner="p1",
            type_line="Creature — Elephant Warrior",
            colors=("green", "blue", "red"),
        )
        _add_card(state, "secret", "Secret Hand Card", owner="p2", zone="hand")
        _add_card(state, "bear", "Grizzly Bears", owner="p2", type_line="Creature — Bear")
        host = _FakeHost(state)
        handler = AvalancheTuskerChoiceHandler()
        prep = handler.prepare(
            host,
            _make_stack_item("tusker", "p1"),
            {"op": AVALANCHE_TUSKER_OP, "controller": "p1", "source_ref": "tusker"},
        )
        ctx_text = str(dict(prep.request.public_context))
        self.assertNotIn("secret", ctx_text)
        self.assertNotIn("Secret Hand Card", ctx_text)

    def test_avalanche_tusker_replay_state_hash_deterministic(self) -> None:
        def run_once() -> str:
            state = _make_state(("p1", "p2"))
            _add_card(
                state,
                "tusker",
                AVALANCHE_TUSKER_NAME,
                owner="p1",
                type_line="Creature — Elephant Warrior",
                colors=("green", "blue", "red"),
            )
            _add_card(state, "bear", "Grizzly Bears", owner="p2", type_line="Creature — Bear")
            host = _FakeHost(state)
            execute_forced_block_lure_and_counter_scaled_burn_intent(
                host,
                AvalancheTuskerIntent(
                    controller="p1",
                    source_ref="tusker",
                    defending_player="p2",
                    target_creature_ref="bear",
                    turn_sequence=1,
                    combat_id="t1-c1",
                ),
            )
            return authoritative_state_hash(state)

        self.assertEqual(run_once(), run_once())

    # ------------------------------------------------------------------
    # Bring Low tests
    # ------------------------------------------------------------------

    def test_bring_low_deals_three_or_five_damage(self) -> None:
        state = _make_state(("p1", "p2"))
        plain = _add_card(state, "plain", "Hill Giant", owner="p2", type_line="Creature — Giant")
        boosted = _add_card(
            state,
            "boosted",
            "Buffed Giant",
            owner="p2",
            type_line="Creature — Giant",
            counters={"+1/+1": 1},
        )
        host = _FakeHost(state)
        handler = BringLowChoiceHandler()
        item = _make_stack_item("bring-low", "p1")

        prep = handler.prepare(
            host,
            item,
            {"op": BRING_LOW_OP, "controller": "p1", "source_ref": "bring-low"},
        )
        self.assertEqual(prep.request.choice.legal_refs, ("boosted", "plain"))

        comp_plain = handler.complete(
            host, prep.request, prep.continuation_effect, {"target_creature_ref": "plain"}
        )
        r_plain = execute_forced_block_lure_and_counter_scaled_burn_intent(
            host, comp_plain.intents[0]
        )
        self.assertTrue(r_plain["resolved"])
        self.assertEqual(r_plain["damage_dealt"], BRING_LOW_BASE_DAMAGE)
        self.assertEqual(plain.marked_damage, 3)

        comp_boosted = handler.complete(
            host, prep.request, prep.continuation_effect, {"target_creature_ref": "boosted"}
        )
        r_boosted = execute_forced_block_lure_and_counter_scaled_burn_intent(
            host, comp_boosted.intents[0]
        )
        self.assertTrue(r_boosted["resolved"])
        self.assertEqual(r_boosted["damage_dealt"], BRING_LOW_COUNTER_DAMAGE)
        self.assertEqual(boosted.marked_damage, 5)
        self.assertEqual(host.events[-1]["code"], BRING_LOW_EVENT)

    def test_bring_low_rejects_illegal_choice_and_fizzles_on_resolution(self) -> None:
        state = _make_state(("p1", "p2"))
        target = _add_card(
            state, "target", "Target Bear", owner="p2", type_line="Creature — Bear"
        )
        _add_card(
            state,
            "prot_red",
            "Red Ward Knight",
            owner="p2",
            type_line="Creature — Knight",
            annotations={"protection_from": ["red"]},
        )
        host = _FakeHost(state)
        handler = BringLowChoiceHandler()
        item = _make_stack_item("bring-low", "p1")

        prep = handler.prepare(
            host,
            item,
            {"op": BRING_LOW_OP, "controller": "p1", "source_ref": "bring-low"},
        )
        self.assertEqual(prep.request.choice.legal_refs, ("target",))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host,
                prep.request,
                prep.continuation_effect,
                {"target_creature_ref": "prot_red"},
            )

        target.zone = "exile"
        res = execute_forced_block_lure_and_counter_scaled_burn_intent(
            host,
            BringLowIntent(
                controller="p1",
                source_ref="bring-low",
                target_creature_ref="target",
            ),
        )
        self.assertFalse(res["resolved"])
        self.assertEqual(res["damage_dealt"], 0)
        self.assertEqual(target.marked_damage, 0)

    def test_bring_low_counter_threshold_and_resolution_check(self) -> None:
        state = _make_state(("p1", "p2"))
        c_minus = _add_card(
            state,
            "minus",
            "Weakened Bear",
            owner="p2",
            counters={"-1/-1": 2, "charge": 3},
        )
        c_multi = _add_card(
            state,
            "multi",
            "Huge Hydra",
            owner="p2",
            counters={"+1/+1": 4},
        )
        self.assertEqual(plus_one_counter_count(c_minus), 0)
        self.assertEqual(bring_low_damage_for(c_minus), 3)
        self.assertEqual(plus_one_counter_count(c_multi), 4)
        self.assertEqual(bring_low_damage_for(c_multi), 5)

        host = _FakeHost(state)
        res_minus = execute_forced_block_lure_and_counter_scaled_burn_intent(
            host,
            BringLowIntent(
                controller="p1", source_ref="bl-1", target_creature_ref="minus"
            ),
        )
        self.assertEqual(res_minus["damage_dealt"], 3)
        self.assertFalse(res_minus["had_plus_one_counter"])

        res_multi = execute_forced_block_lure_and_counter_scaled_burn_intent(
            host,
            BringLowIntent(
                controller="p1", source_ref="bl-2", target_creature_ref="multi"
            ),
        )
        self.assertEqual(res_multi["damage_dealt"], 5)
        self.assertTrue(res_multi["had_plus_one_counter"])

    def test_bring_low_multiplayer_targets_any_creature(self) -> None:
        state = _make_state(("p1", "p2", "p3"))
        _add_card(state, "own_hex", "Own Hexproof", owner="p1", keywords=("hexproof",))
        _add_card(state, "opp2", "Opp Two", owner="p2")
        _add_card(state, "opp3", "Opp Three", owner="p3")
        _add_card(state, "shroud", "Shrouded", owner="p1", keywords=("shroud",))
        host = _FakeHost(state)
        handler = BringLowChoiceHandler()
        prep = handler.prepare(
            host,
            _make_stack_item("bl", "p1"),
            {"op": BRING_LOW_OP, "controller": "p1", "source_ref": "bl"},
        )
        self.assertEqual(prep.request.choice.legal_refs, ("opp2", "opp3", "own_hex"))

        bound = bind_forced_block_lure_and_counter_scaled_burn_effect(
            _make_stack_item("bl", "p1", targets=("opp3",)),
            {"op": BRING_LOW_OP},
        )
        self.assertEqual(bound["target_creature_ref"], "opp3")

    def test_bring_low_public_context_has_no_hidden_info(self) -> None:
        state = _make_state(("p1", "p2"))
        _add_card(state, "secret", "Secret Card", owner="p2", zone="hand")
        _add_card(state, "c1", "Bear", owner="p2")
        host = _FakeHost(state)
        handler = BringLowChoiceHandler()
        prep = handler.prepare(
            host,
            _make_stack_item("bl", "p1"),
            {"op": BRING_LOW_OP, "controller": "p1", "source_ref": "bl"},
        )
        ctx_text = str(dict(prep.request.public_context))
        self.assertNotIn("secret", ctx_text)
        self.assertNotIn("Secret Card", ctx_text)

    def test_bring_low_replay_state_hash_deterministic(self) -> None:
        def run_once() -> str:
            state = _make_state(("p1", "p2"))
            _add_card(
                state,
                "target",
                "Counter Bear",
                owner="p2",
                counters={"+1/+1": 1},
            )
            host = _FakeHost(state)
            execute_forced_block_lure_and_counter_scaled_burn_intent(
                host,
                BringLowIntent(
                    controller="p1",
                    source_ref="bl",
                    target_creature_ref="target",
                ),
            )
            return authoritative_state_hash(state)

        self.assertEqual(run_once(), run_once())


if __name__ == "__main__":
    unittest.main()
