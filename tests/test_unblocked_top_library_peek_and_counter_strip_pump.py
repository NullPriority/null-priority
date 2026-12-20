"""Unit tests for Coral Fighters (unblocked top-library peek, may bottom) and
Hex Parasite ({X}{B/P}: remove up to X counters, +1/+0 until end of turn per
counter actually removed).
"""
from __future__ import annotations

import json
import unittest
from dataclasses import dataclass, field
from typing import Any

from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.unblocked_top_library_peek_and_counter_strip_pump import (
    UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_CHOICE_HANDLERS,
    CoralFightersChoiceHandler,
    HexParasiteChoiceHandler,
    register_unblocked_top_library_peek_and_counter_strip_pump_choices,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.unblocked_top_library_peek_and_counter_strip_pump import (
    CORAL_FIGHTERS_CAPABILITY,
    CORAL_FIGHTERS_EVENT,
    CORAL_FIGHTERS_OP,
    CORAL_FIGHTERS_STATS_KEY,
    CoralFightersIntent,
    HEX_PARASITE_CAPABILITY,
    HEX_PARASITE_EVENT,
    HEX_PARASITE_OP,
    HEX_PARASITE_STATS_KEY,
    HexParasiteIntent,
    bind_unblocked_top_library_peek_and_counter_strip_pump_effect,
    coral_fighters_triggers_on_unblocked,
    execute_unblocked_top_library_peek_and_counter_strip_pump_intent,
    hex_parasite_power_bonus_for_turn,
    is_legal_hex_parasite_target,
    legal_hex_parasite_targets,
    permanent_counters_map,
    top_library_card_ref,
    validate_counter_removals,
)


@dataclass
class _StubCardRecord:
    name: str
    type_line: str = "Creature"
    oracle_id: str = ""
    power: str = "1"
    toughness: str = "1"


class _StubCardDB:
    def __init__(self, records: dict[str, _StubCardRecord] | None = None) -> None:
        self._by_name = dict(records or {})

    def lookup(self, name: str) -> _StubCardRecord | None:
        return self._by_name.get(name)

    def by_oracle_id(self, oracle_id: str) -> _StubCardRecord | None:
        for rec in self._by_name.values():
            if rec.oracle_id == oracle_id:
                return rec
        return None


@dataclass
class _StubCard:
    ref: str
    printed_name: str
    controller: str
    owner: str
    zone: str = "battlefield"
    object_id: str = ""
    oracle_id: str = ""
    type_line: str = "Creature"
    counters: dict[str, int] = field(default_factory=dict)
    annotations: dict[str, Any] = field(default_factory=dict)
    tapped: bool = False
    phased_out: bool = False
    marked_damage: int = 0
    entered_battlefield_turn_sequence: int = 1

    def __post_init__(self) -> None:
        if not self.object_id:
            self.object_id = self.ref


@dataclass
class _StubPlayerState:
    life: int = 20
    in_game: bool = True
    eliminated: bool = False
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
class _StubState:
    players: dict[str, _StubPlayerState]
    cards: dict[str, _StubCard]
    turn_order: tuple[str, ...] = ("p_alpha", "p_beta", "p_gamma")
    turn_sequence: int = 1
    annotations: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class _StubStackItem:
    stack_id: str
    ref: str
    controller: str
    label: str = ""
    kind: str = "ability"
    card_object_id: str = ""
    source_object_id: str = ""
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: dict[str, int] | None = None


class _StubHost:
    def __init__(
        self,
        state: _StubState,
        card_db: _StubCardDB | None = None,
    ) -> None:
        self.state = state
        self.card_db = card_db or _StubCardDB()
        self.active_seats = tuple(state.turn_order)
        self.events: list[tuple[str, str, str, dict[str, Any]]] = []

    def _effective_card_data(self, card: _StubCard) -> dict[str, Any]:
        return {
            "name": card.printed_name,
            "type_line": str(card.annotations.get("type_line") or card.type_line),
        }

    def _type_parts(self, type_line: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
        from quorune.characteristic_evaluation import type_parts

        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(t).casefold() for t in types),
            frozenset(str(s).casefold() for s in subtypes),
            frozenset(str(s).casefold() for s in supertypes),
        )

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.events.append((actor, code, summary, dict(details)))


def _make_coral_host(
    library_refs: list[str],
    *,
    defending: str = "p_beta",
) -> _StubHost:
    cards: dict[str, _StubCard] = {
        "coral_src": _StubCard(
            ref="coral_src",
            printed_name="Coral Fighters",
            controller="p_alpha",
            owner="p_alpha",
            zone="battlefield",
            oracle_id="8a397a64-542f-43fb-bf54-27ac651e1819",
            type_line="Creature — Merfolk Soldier",
        )
    }
    for ref in library_refs:
        cards[ref] = _StubCard(
            ref=ref,
            printed_name=f"Card {ref}",
            controller=defending,
            owner=defending,
            zone="library",
            type_line="Instant",
        )
    players = {
        "p_alpha": _StubPlayerState(),
        "p_beta": _StubPlayerState(),
        "p_gamma": _StubPlayerState(),
    }
    players[defending].zones["library"] = list(library_refs)
    state = _StubState(players=players, cards=cards)
    return _StubHost(
        state,
        card_db=_StubCardDB(
            {
                "Coral Fighters": _StubCardRecord(
                    name="Coral Fighters",
                    type_line="Creature — Merfolk Soldier",
                    oracle_id="8a397a64-542f-43fb-bf54-27ac651e1819",
                )
            }
        ),
    )


def _make_hex_host(
    *,
    target_counters: dict[str, int] | None = None,
    target_zone: str = "battlefield",
    target_controller: str = "p_beta",
    target_annotations: dict[str, Any] | None = None,
    target_phased_out: bool = False,
    alpha_life: int = 20,
    turn_sequence: int = 1,
) -> _StubHost:
    cards: dict[str, _StubCard] = {
        "hex_src": _StubCard(
            ref="hex_src",
            printed_name="Hex Parasite",
            controller="p_alpha",
            owner="p_alpha",
            zone="battlefield",
            oracle_id="c180f21b-f553-4839-80c7-a3ce2fae9b5a",
            type_line="Artifact Creature — Phyrexian Insect",
        ),
        "perm_tgt": _StubCard(
            ref="perm_tgt",
            printed_name="Target Permanent",
            controller=target_controller,
            owner=target_controller,
            zone=target_zone,
            type_line="Planeswalker — Jace",
            counters=dict(target_counters or {}),
            annotations=dict(target_annotations or {}),
            phased_out=target_phased_out,
        ),
    }
    players = {
        "p_alpha": _StubPlayerState(life=alpha_life),
        "p_beta": _StubPlayerState(life=20),
        "p_gamma": _StubPlayerState(life=20),
    }
    state = _StubState(players=players, cards=cards, turn_sequence=turn_sequence)
    return _StubHost(
        state,
        card_db=_StubCardDB(
            {
                "Hex Parasite": _StubCardRecord(
                    name="Hex Parasite",
                    type_line="Artifact Creature — Phyrexian Insect",
                    oracle_id="c180f21b-f553-4839-80c7-a3ce2fae9b5a",
                )
            }
        ),
    )


class UnblockedTopLibraryPeekAndCounterStripPumpTests(unittest.TestCase):
    def test_choice_registry_registers_both_handlers(self) -> None:
        registry = SemanticChoiceRegistry(())
        register_unblocked_top_library_peek_and_counter_strip_pump_choices(registry)
        self.assertIsNotNone(registry.handler_for_operation(CORAL_FIGHTERS_OP))
        self.assertIsNotNone(registry.handler_for_operation(HEX_PARASITE_OP))
        self.assertEqual(
            len(UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_CHOICE_HANDLERS),
            2,
        )

    def test_coral_fighters_trigger_qualification_including_entered_attacking(self) -> None:
        self.assertTrue(
            coral_fighters_triggers_on_unblocked(
                is_attacking=True,
                blockers_declared_for_source=(),
                entered_attacking=False,
            )
        )
        # Ruling 2013-04-15: entering the battlefield attacking and unblocked triggers.
        self.assertTrue(
            coral_fighters_triggers_on_unblocked(
                is_attacking=True,
                blockers_declared_for_source=0,
                entered_attacking=True,
            )
        )
        self.assertFalse(
            coral_fighters_triggers_on_unblocked(
                is_attacking=True,
                blockers_declared_for_source=("blocker_1",),
            )
        )
        self.assertFalse(
            coral_fighters_triggers_on_unblocked(
                is_attacking=False,
                blockers_declared_for_source=0,
            )
        )

    def test_coral_fighters_look_and_put_on_bottom_preserves_privacy(self) -> None:
        host = _make_coral_host(["lib_top", "lib_mid", "lib_bot"])
        handler = CoralFightersChoiceHandler()
        item = _StubStackItem(
            stack_id="s1",
            ref="stk_cf",
            controller="p_alpha",
            source_object_id="coral_src",
            context={"defending_player": "p_beta", "entered_attacking": True},
        )
        bound = bind_unblocked_top_library_peek_and_counter_strip_pump_effect(
            host,
            item,
            {"op": CORAL_FIGHTERS_OP},
        )
        self.assertIsNotNone(bound)
        prep = handler.prepare(host, item, bound or {})
        self.assertIsNotNone(prep.request)
        # Hidden info: top_card_ref MUST NOT appear in public_context.
        self.assertNotIn("top_card_ref", prep.request.public_context)
        self.assertEqual(top_library_card_ref(host, "p_beta"), "lib_top")

        comp = handler.complete(
            host,
            prep.request,
            prep.continuation_effect,
            {"decision": "bottom"},
        )
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_unblocked_top_library_peek_and_counter_strip_pump_intent(
            host,
            comp.intents[0],
        )
        self.assertEqual(actor, "p_alpha")
        self.assertTrue(details["put_on_bottom"])
        self.assertNotIn("looked_at_card_ref", details)
        self.assertEqual(
            host.state.players["p_beta"].zones["library"],
            ["lib_mid", "lib_bot", "lib_top"],
        )
        # Controller's private record stores the looked-at card ref.
        recs = host.state.players["p_alpha"].stats[CORAL_FIGHTERS_STATS_KEY]
        self.assertEqual(recs[-1]["looked_at_card_ref"], "lib_top")
        self.assertEqual(host.events[-1][1], CORAL_FIGHTERS_EVENT)

    def test_coral_fighters_leave_on_top_and_empty_library(self) -> None:
        host = _make_coral_host(["lib_top", "lib_second"])
        handler = CoralFightersChoiceHandler()
        item = _StubStackItem(stack_id="s2", ref="stk_cf2", controller="p_alpha", source_object_id="coral_src")
        prep = handler.prepare(
            host,
            item,
            {"op": CORAL_FIGHTERS_OP, "controller": "p_alpha", "source_ref": "coral_src", "defending_player": "p_beta"},
        )
        comp = handler.complete(host, prep.request, prep.continuation_effect, {"decision": "top"})
        _actor, details = execute_unblocked_top_library_peek_and_counter_strip_pump_intent(host, comp.intents[0])
        self.assertFalse(details["put_on_bottom"])
        self.assertEqual(host.state.players["p_beta"].zones["library"], ["lib_top", "lib_second"])

        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, prep.request, prep.continuation_effect, {"decision": "exile"})

        empty_host = _make_coral_host([], defending="p_gamma")
        empty_prep = handler.prepare(
            empty_host,
            item,
            {"op": CORAL_FIGHTERS_OP, "controller": "p_alpha", "source_ref": "coral_src", "defending_player": "p_gamma"},
        )
        self.assertIsNone(empty_prep.request)
        self.assertIsNotNone(empty_prep.auto_continue)
        _actor2, empty_details = execute_unblocked_top_library_peek_and_counter_strip_pump_intent(
            empty_host,
            empty_prep.preparation_intents[0],
        )
        self.assertTrue(empty_details["library_empty"])
        self.assertFalse(empty_details["looked_at"])

    def test_hex_parasite_x_greater_than_counters_only_pumps_removed(self) -> None:
        # Ruling 2011-06-01: X may exceed counters on permanent; bonus only for counters actually removed.
        host = _make_hex_host(target_counters={"loyalty": 2}, alpha_life=20)
        handler = HexParasiteChoiceHandler()
        item = _StubStackItem(
            stack_id="s3",
            ref="stk_hp",
            controller="p_alpha",
            source_object_id="hex_src",
            targets=("perm_tgt",),
            context={"x_value": 5, "counter_removals": {"loyalty": 2}, "phyrexian_mode": "life", "pay_phyrexian_cost": True},
        )
        bound = bind_unblocked_top_library_peek_and_counter_strip_pump_effect(
            host,
            item,
            {"op": HEX_PARASITE_OP},
        )
        prep = handler.prepare(host, item, bound or {})
        self.assertIsNone(prep.request)
        actor, details = execute_unblocked_top_library_peek_and_counter_strip_pump_intent(
            host,
            prep.preparation_intents[0],
        )
        self.assertEqual(actor, "p_alpha")
        self.assertEqual(details["x_value"], 5)
        self.assertEqual(details["removed_total"], 2)
        self.assertEqual(details["power_bonus_granted"], 2)
        self.assertEqual(host.state.players["p_alpha"].life, 18)
        self.assertEqual(permanent_counters_map(host, "perm_tgt"), {})
        self.assertEqual(hex_parasite_power_bonus_for_turn(host, "p_alpha", "hex_src", turn_sequence=1), 2)
        # Cleanup expires EOT pump on the next turn.
        self.assertEqual(hex_parasite_power_bonus_for_turn(host, "p_alpha", "hex_src", turn_sequence=2), 0)
        self.assertEqual(host.events[-1][1], HEX_PARASITE_EVENT)

    def test_hex_parasite_multi_counter_choice_and_validation(self) -> None:
        # Ruling 2011-06-01: choose how many of each counter kind when multiple kinds exist.
        host = _make_hex_host(target_counters={"+1/+1": 2, "shield": 2})
        handler = HexParasiteChoiceHandler()
        item = _StubStackItem(stack_id="s4", ref="stk_hp2", controller="p_alpha", source_object_id="hex_src")
        prep = handler.prepare(
            host,
            item,
            {
                "op": HEX_PARASITE_OP,
                "controller": "p_alpha",
                "source_ref": "hex_src",
                "target_ref": "perm_tgt",
                "x_value": 3,
            },
        )
        self.assertIsNotNone(prep.request)
        selection = json.dumps({"+1/+1": 1, "shield": 2}, separators=(",", ":"), sort_keys=True)
        self.assertIn(selection, prep.request.choice.legal_values)

        comp = handler.complete(
            host,
            prep.request,
            prep.continuation_effect,
            {"counter_selection": selection},
        )
        _actor, details = execute_unblocked_top_library_peek_and_counter_strip_pump_intent(host, comp.intents[0])
        self.assertEqual(details["removed_total"], 3)
        self.assertEqual(permanent_counters_map(host, "perm_tgt"), {"+1/+1": 1})
        self.assertEqual(host.state.players["p_alpha"].stats[HEX_PARASITE_STATS_KEY][-1]["removed_counters"], {"+1/+1": 1, "shield": 2})

        with self.assertRaises(SemanticNodeError):
            validate_counter_removals({"+1/+1": 2, "shield": 2}, {"+1/+1": 2, "shield": 2}, 3)

    def test_hex_parasite_illegal_target_hexproof_and_insufficient_life(self) -> None:
        hexproof_host = _make_hex_host(
            target_counters={"loyalty": 3},
            target_annotations={"hexproof": True},
        )
        self.assertFalse(is_legal_hex_parasite_target(hexproof_host, "p_alpha", "perm_tgt"))
        self.assertIn("hex_src", legal_hex_parasite_targets(hexproof_host, "p_alpha"))
        self.assertNotIn("perm_tgt", legal_hex_parasite_targets(hexproof_host, "p_alpha"))

        handler = HexParasiteChoiceHandler()
        item = _StubStackItem(stack_id="s5", ref="stk_hp3", controller="p_alpha", source_object_id="hex_src")
        prep = handler.prepare(
            hexproof_host,
            item,
            {
                "op": HEX_PARASITE_OP,
                "controller": "p_alpha",
                "source_ref": "hex_src",
                "target_ref": "perm_tgt",
                "x_value": 2,
            },
        )
        _actor, details = execute_unblocked_top_library_peek_and_counter_strip_pump_intent(
            hexproof_host,
            prep.preparation_intents[0],
        )
        self.assertTrue(details["target_illegal"])
        self.assertEqual(details["removed_total"], 0)
        self.assertEqual(permanent_counters_map(hexproof_host, "perm_tgt"), {"loyalty": 3})

        low_life_host = _make_hex_host(target_counters={"charge": 1}, alpha_life=1)
        with self.assertRaises(SemanticNodeError):
            execute_unblocked_top_library_peek_and_counter_strip_pump_intent(
                low_life_host,
                HexParasiteIntent(
                    controller="p_alpha",
                    source_ref="hex_src",
                    target_ref="perm_tgt",
                    x_value=1,
                    counter_removals=(("charge", 1),),
                    phyrexian_mode="life",
                    pay_phyrexian_cost=True,
                ),
            )

    def test_hex_parasite_negative_x_and_replay_determinism(self) -> None:
        host = _make_hex_host(target_counters={"charge": 2})
        handler = HexParasiteChoiceHandler()
        item = _StubStackItem(stack_id="s6", ref="stk_hp4", controller="p_alpha", source_object_id="hex_src")
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                host,
                item,
                {
                    "op": HEX_PARASITE_OP,
                    "controller": "p_alpha",
                    "source_ref": "hex_src",
                    "target_ref": "perm_tgt",
                    "x_value": -1,
                },
            )
        # Replay two identical intents across fresh hosts produces identical details.
        cf_a = _make_coral_host(["c1", "c2"])
        cf_b = _make_coral_host(["c1", "c2"])
        intent = CoralFightersIntent(
            controller="p_alpha",
            source_ref="coral_src",
            defending_player="p_beta",
            top_card_ref="c1",
            put_on_bottom=True,
        )
        res_a = execute_unblocked_top_library_peek_and_counter_strip_pump_intent(cf_a, intent)
        res_b = execute_unblocked_top_library_peek_and_counter_strip_pump_intent(cf_b, intent)
        self.assertEqual(res_a, res_b)
        self.assertEqual(
            cf_a.state.players["p_beta"].zones["library"],
            cf_b.state.players["p_beta"].zones["library"],
        )


if __name__ == "__main__":
    unittest.main()
