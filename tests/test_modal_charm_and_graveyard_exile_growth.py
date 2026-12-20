"""Tests for Mardu Charm and Rakshasa Vizier semantic runtime, choice handlers,
and wire specs.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    read_capability_registry_document,
)
from quorune.semantic_choices.modal_charm_and_graveyard_exile_growth import (
    MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_CHOICE_HANDLERS,
    MarduCharmChoiceHandler,
    RakshasaVizierChoiceHandler,
    register_modal_charm_and_graveyard_exile_growth_choices,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.modal_charm_and_graveyard_exile_growth import (
    MARDU_CHARM_CAPABILITY,
    MARDU_CHARM_DAMAGE_AMOUNT,
    MARDU_CHARM_EVENT,
    MARDU_CHARM_MODE_DAMAGE,
    MARDU_CHARM_MODE_DISCARD,
    MARDU_CHARM_MODE_TOKENS,
    MARDU_CHARM_NAME,
    MARDU_CHARM_OP,
    MARDU_CHARM_ORACLE_ID,
    MARDU_CHARM_TOKEN_COUNT,
    MARDU_CHARM_TOKEN_KEYWORD,
    MarduCharmIntent,
    RAKSHASA_VIZIER_CAPABILITY,
    RAKSHASA_VIZIER_EVENT,
    RAKSHASA_VIZIER_NAME,
    RAKSHASA_VIZIER_OP,
    RAKSHASA_VIZIER_ORACLE_ID,
    RakshasaVizierIntent,
    bind_modal_charm_and_graveyard_exile_growth_effect,
    execute_modal_charm_and_graveyard_exile_growth_intent,
    exile_cards_from_graveyard_batch,
    has_mardu_charm_first_strike,
    plus_one_counter_count,
)
from tests.common import resolve_pinned_card_db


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
    seats: tuple[str, ...] = ("seat-a", "seat-b", "seat-c"),
    *,
    life: int = 40,
    turn_sequence: int = 1,
) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True, life=life)
        for seat in seats
    }
    state = GameState(
        game_id="test-mardu-modal-gy-exile",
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
    state.turn_sequence = turn_sequence
    return state


def _add_card(
    state: GameState,
    ref: str,
    *,
    name: str,
    type_line: str,
    owner: str,
    controller: str | None = None,
    zone: str = "hand",
    oracle_id: str | None = None,
    annotations: dict[str, Any] | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    ann = dict(annotations or {})
    ann.setdefault("type_line", type_line)
    card = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=oracle_id or f"oid-{ref}",
        printed_name=name,
        marked_damage=0,
        owner=owner,
        controller=ctrl,
        zone=zone,
        annotations=ann,
    )
    state.cards[ref] = card
    if zone == "hand":
        hand = getattr(state.players[owner], "hand", None)
        if isinstance(hand, list):
            hand.append(ref)
    elif zone == "graveyard":
        gy = getattr(state.players[owner], "graveyard", None)
        if isinstance(gy, list):
            gy.append(ref)
    elif zone == "battlefield":
        bf = getattr(state, "battlefield", None)
        if isinstance(bf, list):
            bf.append(ref)
    elif zone == "exile":
        exile = getattr(state, "exile", None)
        if isinstance(exile, list):
            exile.append(ref)
    return card


def _make_stack_item(
    ref: str,
    name: str,
    controller: str,
    *,
    kind: str = "spell",
    targets: tuple[str, ...] = (),
    context: dict[str, Any] | None = None,
) -> StackItem:
    return StackItem(
        stack_id=f"stack-{ref}",
        ref=ref,
        kind=kind,
        controller=controller,
        label=name,
        targets=list(targets),
        mana_spent_counts=None,
        context=dict(context or {}),
    )


class ModalCharmAndGraveyardExileGrowthTests(unittest.TestCase):
    def test_modal_charm_and_graveyard_exile_growth_registration_and_wire_specs(
        self,
    ) -> None:
        registry = SemanticChoiceRegistry(())
        register_modal_charm_and_graveyard_exile_growth_choices(registry)
        self.assertEqual(
            registry.handler_for_operation(MARDU_CHARM_OP).handler_id,
            MarduCharmChoiceHandler.handler_id,
        )
        self.assertEqual(
            registry.handler_for_operation(RAKSHASA_VIZIER_OP).handler_id,
            RakshasaVizierChoiceHandler.handler_id,
        )
        self.assertEqual(len(MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_CHOICE_HANDLERS), 2)

        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "modal_charm_and_graveyard_exile_growth.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        by_name = {h["card_name"]: h for h in data["handlers"]}
        self.assertIn(MARDU_CHARM_NAME, by_name)
        self.assertIn(RAKSHASA_VIZIER_NAME, by_name)
        self.assertEqual(
            by_name[MARDU_CHARM_NAME]["nodes"][0]["capability_deps"],
            [MARDU_CHARM_CAPABILITY],
        )
        self.assertEqual(
            by_name[RAKSHASA_VIZIER_NAME]["nodes"][0]["capability_deps"],
            [RAKSHASA_VIZIER_CAPABILITY],
        )

    def test_modal_charm_and_graveyard_exile_growth_oracle_ir(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        cap_reg = CapabilityRegistry(
            read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        )
        mardu_rec = db.lookup(MARDU_CHARM_NAME)
        self.assertIsNotNone(mardu_rec)
        self.assertEqual(mardu_rec.oracle_id, MARDU_CHARM_ORACLE_ID)
        mardu_ir = compile_oracle_card(mardu_rec, capability_registry=cap_reg)
        self.assertGreaterEqual(len(mardu_ir.faces[0].nodes), 1)

        vizier_rec = db.lookup(RAKSHASA_VIZIER_NAME)
        self.assertIsNotNone(vizier_rec)
        self.assertEqual(vizier_rec.oracle_id, RAKSHASA_VIZIER_ORACLE_ID)
        vizier_ir = compile_oracle_card(vizier_rec, capability_registry=cap_reg)
        self.assertGreaterEqual(len(vizier_ir.faces[0].nodes), 1)

    def test_mardu_charm_damage_mode_and_illegal_target_fizzle(self) -> None:
        state = _make_state()
        _add_card(
            state,
            "creature-1",
            name="Hill Giant",
            type_line="Creature — Giant",
            owner="seat-b",
            zone="battlefield",
        )
        _add_card(
            state,
            "hexproof-1",
            name="Hexproof Bear",
            type_line="Creature — Bear",
            owner="seat-b",
            zone="battlefield",
            annotations={"hexproof": True},
        )
        host = _FakeHost(state)
        handler = MarduCharmChoiceHandler()
        item = _make_stack_item("mc-1", MARDU_CHARM_NAME, "seat-a")

        # Mode selection step
        mode_prep = handler.prepare(host, item, {"op": MARDU_CHARM_OP, "controller": "seat-a", "source_ref": "mc-1"})
        self.assertIsNotNone(mode_prep.request)
        mode_done = handler.complete(
            host,
            mode_prep.request,
            mode_prep.continuation_effect,
            {"mode": MARDU_CHARM_MODE_DAMAGE},
        )
        self.assertEqual(len(mode_done.prepend_effects), 1)

        # Creature selection excludes hexproof opponent creature
        target_prep = handler.prepare(host, item, dict(mode_done.prepend_effects[0]))
        self.assertIsNotNone(target_prep.request)
        self.assertEqual(target_prep.request.choice.legal_refs, ("creature-1",))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host,
                target_prep.request,
                target_prep.continuation_effect,
                {"target_ref": "hexproof-1"},
            )
        target_done = handler.complete(
            host,
            target_prep.request,
            target_prep.continuation_effect,
            {"target_ref": "creature-1"},
        )
        _actor, details = execute_modal_charm_and_graveyard_exile_growth_intent(
            host, target_done.intents[0]
        )
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["damage_dealt"], MARDU_CHARM_DAMAGE_AMOUNT)
        self.assertEqual(state.cards["creature-1"].marked_damage, 4)
        self.assertEqual(state.cards["creature-1"].annotations["damage_marked"], 4)

        # Target becomes illegal before resolution -> fizzles
        state.cards["creature-1"].annotations["hexproof"] = True
        _actor2, fizzle_details = execute_modal_charm_and_graveyard_exile_growth_intent(
            host,
            MarduCharmIntent(
                controller="seat-a",
                source_ref="mc-2",
                mode=MARDU_CHARM_MODE_DAMAGE,
                target_ref="creature-1",
            ),
        )
        self.assertTrue(fizzle_details["fizzled"])
        self.assertEqual(fizzle_details["damage_dealt"], 0)
        self.assertEqual(state.cards["creature-1"].marked_damage, 4)
        self.assertEqual(state.cards["creature-1"].annotations["damage_marked"], 4)
        self.assertEqual(host.events[-1]["code"], MARDU_CHARM_EVENT)

    def test_mardu_charm_tokens_mode_and_first_strike_eot(self) -> None:
        state = _make_state(turn_sequence=3)
        host = _FakeHost(state)
        handler = MarduCharmChoiceHandler()
        item = _make_stack_item("mc-tok", MARDU_CHARM_NAME, "seat-a")
        bound = bind_modal_charm_and_graveyard_exile_growth_effect(
            host,
            item,
            {"op": MARDU_CHARM_OP, "mode": MARDU_CHARM_MODE_TOKENS},
        )
        self.assertIsNotNone(bound)
        prep = handler.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        _actor, details = execute_modal_charm_and_graveyard_exile_growth_intent(
            host, prep.preparation_intents[0]
        )
        self.assertEqual(len(details["created_token_refs"]), MARDU_CHARM_TOKEN_COUNT)
        self.assertEqual(details["granted_keyword"], MARDU_CHARM_TOKEN_KEYWORD)
        for tok_ref in details["created_token_refs"]:
            tok = state.cards[tok_ref]
            self.assertEqual(tok.zone, "battlefield")
            self.assertEqual(tok.controller, "seat-a")
            self.assertEqual(tok.annotations["power"], 1)
            self.assertEqual(tok.annotations["toughness"], 1)
            self.assertEqual(tok.annotations["colors"], ["W"])
            self.assertTrue(tok.annotations["is_token"])
            self.assertTrue(has_mardu_charm_first_strike(host, tok, turn_sequence=3))
            self.assertFalse(has_mardu_charm_first_strike(host, tok, turn_sequence=4))

    def test_mardu_charm_discard_mode_reveals_and_discards_noncreature_nonland(
        self,
    ) -> None:
        state = _make_state()
        _add_card(state, "hand-land", name="Plains", type_line="Basic Land — Plains", owner="seat-b")
        _add_card(state, "hand-cre", name="Grizzly Bears", type_line="Creature — Bear", owner="seat-b")
        _add_card(
            state,
            "hand-art-cre",
            name="Ornithopter",
            type_line="Artifact Creature — Thopter",
            owner="seat-b",
        )
        _add_card(
            state,
            "hand-sorc",
            name="Divination",
            type_line="Sorcery",
            owner="seat-b",
        )
        host = _FakeHost(state)
        handler = MarduCharmChoiceHandler()
        item = _make_stack_item("mc-disc", MARDU_CHARM_NAME, "seat-a")
        prep = handler.prepare(
            host,
            item,
            {
                "op": MARDU_CHARM_OP,
                "controller": "seat-a",
                "source_ref": "mc-disc",
                "mode": MARDU_CHARM_MODE_DISCARD,
                "target_player": "seat-b",
            },
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("hand-sorc",))
        self.assertEqual(
            set(prep.request.public_context["revealed_hand_refs"]),
            {"hand-land", "hand-cre", "hand-art-cre", "hand-sorc"},
        )
        done = handler.complete(
            host,
            prep.request,
            prep.continuation_effect,
            {"chosen_card_ref": "hand-sorc"},
        )
        _actor, details = execute_modal_charm_and_graveyard_exile_growth_intent(
            host, done.intents[0]
        )
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["discarded_ref"], "hand-sorc")
        self.assertEqual(state.cards["hand-sorc"].zone, "graveyard")
        self.assertEqual(len(details["revealed_hand_refs"]), 4)

    def test_mardu_charm_discard_rejects_creature_and_land(self) -> None:
        state = _make_state()
        _add_card(state, "c-land", name="Swamp", type_line="Basic Land — Swamp", owner="seat-b")
        _add_card(state, "c-cre", name="Runeclaw Bear", type_line="Creature — Bear", owner="seat-b")
        _add_card(state, "c-inst", name="Lightning Bolt", type_line="Instant", owner="seat-b")
        host = _FakeHost(state)
        handler = MarduCharmChoiceHandler()
        item = _make_stack_item("mc-neg", MARDU_CHARM_NAME, "seat-a")
        for illegal_ref in ("c-land", "c-cre"):
            with self.assertRaises(SemanticChoiceError):
                handler.prepare(
                    host,
                    item,
                    {
                        "op": MARDU_CHARM_OP,
                        "controller": "seat-a",
                        "source_ref": "mc-neg",
                        "mode": MARDU_CHARM_MODE_DISCARD,
                        "target_player": "seat-b",
                        "chosen_card_ref": illegal_ref,
                    },
                )
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                host,
                item,
                {
                    "op": MARDU_CHARM_OP,
                    "controller": "seat-a",
                    "source_ref": "mc-neg",
                    "mode": "invalid_mode",
                },
            )

    def test_mardu_charm_discard_multiplayer_opponent_selection(self) -> None:
        state = _make_state(seats=("seat-a", "seat-b", "seat-c"))
        _add_card(state, "b-cre", name="Bear", type_line="Creature — Bear", owner="seat-b")
        _add_card(state, "c-art", name="Sol Ring", type_line="Artifact", owner="seat-c")
        host = _FakeHost(state)
        handler = MarduCharmChoiceHandler()
        item = _make_stack_item("mc-mp", MARDU_CHARM_NAME, "seat-a")

        opp_prep = handler.prepare(
            host,
            item,
            {
                "op": MARDU_CHARM_OP,
                "controller": "seat-a",
                "source_ref": "mc-mp",
                "mode": MARDU_CHARM_MODE_DISCARD,
            },
        )
        self.assertIsNotNone(opp_prep.request)
        self.assertEqual(opp_prep.request.choice.legal_values, ("seat-b", "seat-c"))

        # Opponent with only creatures still reveals and discards nothing
        only_cre_done = handler.complete(
            host,
            opp_prep.request,
            opp_prep.continuation_effect,
            {"target_player": "seat-b"},
        )
        self.assertEqual(len(only_cre_done.intents), 1)
        _actor, empty_disc = execute_modal_charm_and_graveyard_exile_growth_intent(
            host, only_cre_done.intents[0]
        )
        self.assertEqual(empty_disc["discarded_ref"], "")
        self.assertEqual(empty_disc["revealed_hand_refs"], ["b-cre"])

        # Opponent with Sol Ring gets prompted to discard it
        sol_prep_done = handler.complete(
            host,
            opp_prep.request,
            opp_prep.continuation_effect,
            {"target_player": "seat-c"},
        )
        self.assertEqual(len(sol_prep_done.prepend_effects), 1)
        self.assertEqual(sol_prep_done.prepend_effects[0]["target_player"], "seat-c")

    def test_rakshasa_vizier_delve_batch_triggers_once(self) -> None:
        state = _make_state()
        vizier = _add_card(
            state,
            "vizier-1",
            name=RAKSHASA_VIZIER_NAME,
            type_line="Creature — Demon",
            owner="seat-a",
            zone="battlefield",
            oracle_id=RAKSHASA_VIZIER_ORACLE_ID,
        )
        for idx in range(3):
            _add_card(
                state,
                f"gy-{idx}",
                name=f"Card {idx}",
                type_line="Sorcery",
                owner="seat-a",
                zone="graveyard",
            )
        host = _FakeHost(state)
        results = exile_cards_from_graveyard_batch(
            host,
            "seat-a",
            ("gy-0", "gy-1", "gy-2"),
            cause="delve",
        )
        # Ruling 1 (2014-09-20): single delve action triggers ONCE for 3 counters
        self.assertEqual(len(results), 1)
        _actor, details = results[0]
        self.assertTrue(details["triggered"])
        self.assertEqual(details["trigger_count"], 1)
        self.assertEqual(details["counters_added"], 3)
        self.assertEqual(plus_one_counter_count(vizier), 3)
        for idx in range(3):
            self.assertEqual(state.cards[f"gy-{idx}"].zone, "exile")
        self.assertEqual(host.events[-1]["code"], RAKSHASA_VIZIER_EVENT)

    def test_rakshasa_vizier_separate_actions_trigger_separately(self) -> None:
        state = _make_state()
        vizier = _add_card(
            state,
            "vizier-2",
            name=RAKSHASA_VIZIER_NAME,
            type_line="Creature — Demon",
            owner="seat-a",
            zone="battlefield",
            oracle_id=RAKSHASA_VIZIER_ORACLE_ID,
        )
        _add_card(state, "g-a", name="A", type_line="Instant", owner="seat-a", zone="graveyard")
        _add_card(state, "g-b", name="B", type_line="Instant", owner="seat-a", zone="graveyard")
        _add_card(state, "g-c", name="C", type_line="Instant", owner="seat-a", zone="graveyard")
        host = _FakeHost(state)
        r1 = exile_cards_from_graveyard_batch(host, "seat-a", ("g-a", "g-b"), cause="delve")
        r2 = exile_cards_from_graveyard_batch(host, "seat-a", ("g-c",), cause="flashback")
        self.assertEqual(len(r1), 1)
        self.assertEqual(len(r2), 1)
        self.assertEqual(r1[0][1]["counters_added"], 2)
        self.assertEqual(r2[0][1]["counters_added"], 1)
        self.assertEqual(plus_one_counter_count(vizier), 3)

    def test_rakshasa_vizier_replacement_effect_does_not_trigger(self) -> None:
        state = _make_state()
        vizier = _add_card(
            state,
            "vizier-3",
            name=RAKSHASA_VIZIER_NAME,
            type_line="Creature — Demon",
            owner="seat-a",
            zone="battlefield",
            oracle_id=RAKSHASA_VIZIER_ORACLE_ID,
        )
        _add_card(
            state,
            "rep-1",
            name="Replaced Card",
            type_line="Creature — Elf",
            owner="seat-a",
            zone="battlefield",
        )
        host = _FakeHost(state)
        # Ruling 2 (2014-09-20): exiled "instead" of going to graveyard -> no trigger
        results = exile_cards_from_graveyard_batch(
            host,
            "seat-a",
            ("rep-1",),
            cause="rest_in_peace_replacement",
            is_replacement=True,
            origin_zone="battlefield",
        )
        self.assertEqual(len(results), 1)
        self.assertFalse(results[0][1]["triggered"])
        self.assertEqual(results[0][1]["counters_added"], 0)
        self.assertEqual(plus_one_counter_count(vizier), 0)

    def test_rakshasa_vizier_ignores_opponent_graveyard_exile(self) -> None:
        state = _make_state(seats=("seat-a", "seat-b"))
        vizier = _add_card(
            state,
            "vizier-4",
            name=RAKSHASA_VIZIER_NAME,
            type_line="Creature — Demon",
            owner="seat-a",
            zone="battlefield",
            oracle_id=RAKSHASA_VIZIER_ORACLE_ID,
        )
        _add_card(
            state,
            "opp-gy",
            name="Opponent Spell",
            type_line="Sorcery",
            owner="seat-b",
            zone="graveyard",
        )
        host = _FakeHost(state)
        results = exile_cards_from_graveyard_batch(
            host,
            "seat-b",
            ("opp-gy",),
            cause="opponent_delve",
        )
        self.assertEqual(results, [])
        self.assertEqual(plus_one_counter_count(vizier), 0)

    def test_modal_charm_and_graveyard_exile_growth_state_hash_determinism(
        self,
    ) -> None:
        def run_once() -> str:
            state = _make_state(turn_sequence=2)
            _add_card(
                state,
                "vizier-det",
                name=RAKSHASA_VIZIER_NAME,
                type_line="Creature — Demon",
                owner="seat-a",
                zone="battlefield",
                oracle_id=RAKSHASA_VIZIER_ORACLE_ID,
            )
            _add_card(
                state,
                "gy-det-1",
                name="Spell 1",
                type_line="Instant",
                owner="seat-a",
                zone="graveyard",
            )
            _add_card(
                state,
                "gy-det-2",
                name="Spell 2",
                type_line="Sorcery",
                owner="seat-a",
                zone="graveyard",
            )
            host = _FakeHost(state)
            execute_modal_charm_and_graveyard_exile_growth_intent(
                host,
                MarduCharmIntent(
                    controller="seat-a",
                    source_ref="mc-det",
                    mode=MARDU_CHARM_MODE_TOKENS,
                    turn_sequence=2,
                ),
            )
            exile_cards_from_graveyard_batch(
                host,
                "seat-a",
                ("gy-det-1", "gy-det-2"),
                cause="delve",
                turn_sequence=2,
            )
            return authoritative_state_hash(state)

        self.assertEqual(run_once(), run_once())


if __name__ == "__main__":
    unittest.main()
