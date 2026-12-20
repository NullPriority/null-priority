"""Tests for First Response (upkeep intervening-if trigger checking life lost
last turn to create a 1/1 white Soldier token) and Sanctified Charge (+2/+1 EOT
to creatures you control and first strike EOT to white creatures you control).
"""
from __future__ import annotations

import unittest
from dataclasses import dataclass, field
from typing import Any

from quorune.characteristic_evaluation import type_parts
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.upkeep_life_loss_token_and_color_anthem import (
    FirstResponseChoiceHandler,
    SanctifiedChargeChoiceHandler,
    UPKEEP_LIFE_LOSS_TOKEN_AND_COLOR_ANTHEM_CHOICE_HANDLERS,
)
from quorune.semantic_runtime.upkeep_life_loss_token_and_color_anthem import (
    FIRST_RESPONSE_CAPABILITY,
    FIRST_RESPONSE_EVENT,
    FIRST_RESPONSE_OP,
    FIRST_RESPONSE_STATS_KEY,
    FirstResponseUpkeepTokenIntent,
    SANCTIFIED_CHARGE_CAPABILITY,
    SANCTIFIED_CHARGE_EOT_KEY,
    SANCTIFIED_CHARGE_EVENT,
    SANCTIFIED_CHARGE_KEYWORD,
    SANCTIFIED_CHARGE_OP,
    SANCTIFIED_CHARGE_POWER_BONUS,
    SANCTIFIED_CHARGE_STATS_KEY,
    SANCTIFIED_CHARGE_TOUGHNESS_BONUS,
    SOLDIER_TOKEN_COLORS,
    SOLDIER_TOKEN_NAME,
    SOLDIER_TOKEN_POWER,
    SOLDIER_TOKEN_TOUGHNESS,
    SanctifiedChargeIntent,
    clear_sanctified_charge_eot,
    execute_first_response_upkeep_token,
    execute_sanctified_charge_color_anthem,
    player_lost_life_last_turn,
    record_player_life_loss_this_turn,
)


@dataclass
class _FakePlayer:
    seat: str
    life: int = 40
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class _FakeCard:
    ref: str
    object_id: str
    name: str
    type_line: str
    controller: str
    owner: str
    zone: str = "battlefield"
    colors: tuple[str, ...] = ()
    power: int = 1
    toughness: int = 1
    power_bonus_eot: int = 0
    toughness_bonus_eot: int = 0
    phased_out: bool = False
    is_token: bool = False
    tapped: bool = False
    summoning_sick: bool = False
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _FakeTurnHistoryEvent:
    kind: str
    target: str | None = None
    actor: str | None = None
    amount: int = 0


@dataclass
class _FakeTurnHistory:
    turn_sequence: int = 2
    previous_turn_sequence: int | None = 1
    previous_events: list[_FakeTurnHistoryEvent] = field(default_factory=list)


@dataclass
class _FakeState:
    turn_sequence: int = 2
    players: dict[str, _FakePlayer] = field(default_factory=dict)
    cards: dict[str, _FakeCard] = field(default_factory=dict)
    battlefield: list[str] = field(default_factory=list)
    events: list[tuple[str, str, str, dict[str, Any]]] = field(default_factory=list)
    turn_history: _FakeTurnHistory | None = None

    def _effective_card_data(self, card: Any) -> dict[str, Any]:
        return {
            "name": getattr(card, "name", ""),
            "type_line": getattr(card, "type_line", ""),
            "colors": list(getattr(card, "colors", ())),
        }

    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]:
        return type_parts(type_line)


class _FakeHost:
    def __init__(self, state: _FakeState) -> None:
        self.state = state

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.state.events.append((actor, code, summary, dict(details)))

    def log_event(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self._log(actor, code, summary, details)

    def _effective_card_data(self, card: Any) -> dict[str, Any]:
        return self.state._effective_card_data(card)

    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]:
        return self.state._type_parts(type_line)


@dataclass
class _FakeStackItem:
    ref: str
    controller: str
    owner: str
    mana_spent_counts: dict[str, int] | None = None


def _make_host(turn_sequence: int = 2) -> _FakeHost:
    state = _FakeState(
        turn_sequence=turn_sequence,
        players={
            "p1": _FakePlayer(seat="p1", life=40),
            "p2": _FakePlayer(seat="p2", life=40),
            "p3": _FakePlayer(seat="p3", life=40),
        },
    )
    return _FakeHost(state)


class UpkeepLifeLossTokenAndColorAnthemTests(unittest.TestCase):
    def test_choice_handlers_register_and_roundtrip_auto_continue(self) -> None:
        registry = SemanticChoiceRegistry(())
        for handler in UPKEEP_LIFE_LOSS_TOKEN_AND_COLOR_ANTHEM_CHOICE_HANDLERS:
            registry.register(handler)

        fr_h = registry.handler_for_operation(FIRST_RESPONSE_OP)
        sc_h = registry.handler_for_operation(SANCTIFIED_CHARGE_OP)
        self.assertIsInstance(fr_h, FirstResponseChoiceHandler)
        self.assertIsInstance(sc_h, SanctifiedChargeChoiceHandler)
        self.assertEqual(fr_h.capability_dependencies, (FIRST_RESPONSE_CAPABILITY,))
        self.assertEqual(sc_h.capability_dependencies, (SANCTIFIED_CHARGE_CAPABILITY,))

        host = _make_host(turn_sequence=2)
        item = _FakeStackItem(ref="stack-1", controller="p1", owner="p1")

        fr_prep = fr_h.prepare(host, item, {"controller": "p1", "source_ref": "fr-1"})
        self.assertIsNone(fr_prep.request)
        self.assertIsNotNone(fr_prep.auto_continue)
        self.assertEqual(len(fr_prep.preparation_intents), 1)
        self.assertIsInstance(fr_prep.preparation_intents[0], FirstResponseUpkeepTokenIntent)
        fr_done = fr_h.complete(host, item, fr_prep.continuation_effect, {})
        self.assertEqual(fr_done.intents, ())
        self.assertFalse(fr_done.repeat_effect)

        sc_prep = sc_h.prepare(host, item, {"controller": "p1", "source_ref": "sc-1"})
        self.assertIsNone(sc_prep.request)
        self.assertIsNotNone(sc_prep.auto_continue)
        self.assertEqual(len(sc_prep.preparation_intents), 1)
        self.assertIsInstance(sc_prep.preparation_intents[0], SanctifiedChargeIntent)
        sc_done = sc_h.complete(host, item, sc_prep.continuation_effect, {})
        self.assertEqual(sc_done.intents, ())
        self.assertFalse(sc_done.repeat_effect)

    def test_first_response_creates_one_soldier_token_with_summoning_sickness(self) -> None:
        host = _make_host(turn_sequence=3)
        # Multiple life-loss instances totaling 10 life last turn -> still only ONE token.
        record_player_life_loss_this_turn(host, "p1", 3, turn_sequence=2)
        record_player_life_loss_this_turn(host, "p1", 7, turn_sequence=2)

        result = execute_first_response_upkeep_token(
            host,
            FirstResponseUpkeepTokenIntent(controller="p1", source_ref="fr-1"),
        )
        self.assertTrue(result["lost_life_last_turn"])
        self.assertEqual(result["created_token_count"], 1)
        self.assertTrue(result["summoning_sick"])
        token_ref = result["token_ref"]
        self.assertIsNotNone(token_ref)
        token = host.state.cards[token_ref]
        self.assertEqual(token.name, SOLDIER_TOKEN_NAME)
        self.assertEqual(token.colors, SOLDIER_TOKEN_COLORS)
        self.assertEqual(token.power, SOLDIER_TOKEN_POWER)
        self.assertEqual(token.toughness, SOLDIER_TOKEN_TOUGHNESS)
        self.assertTrue(token.is_token)
        self.assertTrue(token.summoning_sick)
        self.assertEqual(token.controller, "p1")
        self.assertEqual(len(host.state.players["p1"].stats[FIRST_RESPONSE_STATS_KEY]), 1)
        self.assertTrue(any(code == FIRST_RESPONSE_EVENT for _, code, _, _ in host.state.events))

    def test_first_response_triggers_despite_net_life_gain_last_turn(self) -> None:
        # Ruling 3: lost 2 life and gained 8 life last turn -> still triggers!
        host = _make_host(turn_sequence=2)
        record_player_life_loss_this_turn(host, "p1", 2, turn_sequence=1)
        host.state.players["p1"].life = 46  # Net +6 life overall.

        self.assertTrue(player_lost_life_last_turn(host, "p1"))
        result = execute_first_response_upkeep_token(
            host,
            FirstResponseUpkeepTokenIntent(controller="p1", source_ref="fr-1"),
        )
        self.assertEqual(result["created_token_count"], 1)

    def test_first_response_does_not_trigger_on_turn_one_or_without_life_loss(self) -> None:
        host_t1 = _make_host(turn_sequence=1)
        self.assertFalse(player_lost_life_last_turn(host_t1, "p1"))
        res_t1 = execute_first_response_upkeep_token(
            host_t1,
            FirstResponseUpkeepTokenIntent(controller="p1", source_ref="fr-1"),
        )
        self.assertEqual(res_t1["created_token_count"], 0)
        self.assertIsNone(res_t1["token_ref"])

        host_t3 = _make_host(turn_sequence=3)
        # Opponent lost life last turn, not p1; p1 lost life two turns ago (stale).
        record_player_life_loss_this_turn(host_t3, "p2", 4, turn_sequence=2)
        record_player_life_loss_this_turn(host_t3, "p1", 4, turn_sequence=1)
        self.assertFalse(player_lost_life_last_turn(host_t3, "p1"))
        res_t3 = execute_first_response_upkeep_token(
            host_t3,
            FirstResponseUpkeepTokenIntent(controller="p1", source_ref="fr-1"),
        )
        self.assertEqual(res_t3["created_token_count"], 0)

    def test_first_response_reads_turn_history_damage_as_life_loss(self) -> None:
        # Ruling 4: damage dealt to you causes you to lose that much life.
        host = _make_host(turn_sequence=2)
        host.state.turn_history = _FakeTurnHistory(
            turn_sequence=2,
            previous_turn_sequence=1,
            previous_events=[
                _FakeTurnHistoryEvent(kind="player_damaged", target="p1", amount=3),
            ],
        )
        self.assertTrue(player_lost_life_last_turn(host, "p1"))
        self.assertFalse(player_lost_life_last_turn(host, "p2"))

    def test_first_response_multiplayer_and_replay_determinism(self) -> None:
        def _run() -> dict[str, Any]:
            host = _make_host(turn_sequence=4)
            record_player_life_loss_this_turn(host, "p2", 1, turn_sequence=3)
            # p1 checks on p2's upkeep; p1 didn't lose life, p2 did.
            res_p1 = execute_first_response_upkeep_token(
                host,
                FirstResponseUpkeepTokenIntent(controller="p1", source_ref="fr-p1"),
            )
            res_p2 = execute_first_response_upkeep_token(
                host,
                FirstResponseUpkeepTokenIntent(controller="p2", source_ref="fr-p2"),
            )
            return {
                "seat_one_count": res_p1["created_token_count"],
                "seat_two_count": res_p2["created_token_count"],
                "seat_two_token_ref": res_p2["token_ref"],
            }

        first = _run()
        second = _run()
        self.assertEqual(first, second)
        self.assertEqual(first["seat_one_count"], 0)
        self.assertEqual(first["seat_two_count"], 1)

    def test_sanctified_charge_pumps_all_controlled_and_grants_first_strike_only_to_white(self) -> None:
        host = _make_host(turn_sequence=4)
        white_c = _FakeCard(
            ref="c-w",
            object_id="c-w",
            name="Knight",
            type_line="Creature — Human Knight",
            controller="p1",
            owner="p1",
            colors=("W",),
            power=2,
            toughness=2,
        )
        multi_w_c = _FakeCard(
            ref="c-wu",
            object_id="c-wu",
            name="Azorius Recruit",
            type_line="Creature — Bird Soldier",
            controller="p1",
            owner="p1",
            colors=("W", "U"),
            power=1,
            toughness=3,
        )
        green_c = _FakeCard(
            ref="c-g",
            object_id="c-g",
            name="Grizzly Bears",
            type_line="Creature — Bear",
            controller="p1",
            owner="p1",
            colors=("G",),
            power=2,
            toughness=2,
        )
        opp_white = _FakeCard(
            ref="c-opp",
            object_id="c-opp",
            name="Opponent Knight",
            type_line="Creature — Knight",
            controller="p2",
            owner="p2",
            colors=("W",),
            power=2,
            toughness=2,
        )
        phased_white = _FakeCard(
            ref="c-phased",
            object_id="c-phased",
            name="Phased Angel",
            type_line="Creature — Angel",
            controller="p1",
            owner="p1",
            colors=("W",),
            phased_out=True,
        )
        non_creature = _FakeCard(
            ref="c-ench",
            object_id="c-ench",
            name="White Enchantment",
            type_line="Enchantment",
            controller="p1",
            owner="p1",
            colors=("W",),
        )
        for c in (white_c, multi_w_c, green_c, opp_white, phased_white, non_creature):
            host.state.cards[c.ref] = c
            host.state.battlefield.append(c.ref)

        res = execute_sanctified_charge_color_anthem(
            host,
            SanctifiedChargeIntent(controller="p1", source_ref="sc-1"),
        )
        self.assertEqual(set(res["pumped_refs"]), {"c-w", "c-wu", "c-g"})
        self.assertEqual(set(res["first_strike_refs"]), {"c-w", "c-wu"})
        self.assertEqual(white_c.power_bonus_eot, SANCTIFIED_CHARGE_POWER_BONUS)
        self.assertEqual(white_c.toughness_bonus_eot, SANCTIFIED_CHARGE_TOUGHNESS_BONUS)
        self.assertIn(SANCTIFIED_CHARGE_KEYWORD, white_c.annotations.get("keywords_eot", []))
        self.assertIn(SANCTIFIED_CHARGE_KEYWORD, multi_w_c.annotations.get("keywords_eot", []))
        self.assertEqual(green_c.power_bonus_eot, SANCTIFIED_CHARGE_POWER_BONUS)
        self.assertEqual(green_c.toughness_bonus_eot, SANCTIFIED_CHARGE_TOUGHNESS_BONUS)
        self.assertNotIn(SANCTIFIED_CHARGE_KEYWORD, green_c.annotations.get("keywords_eot", []))
        self.assertEqual(opp_white.power_bonus_eot, 0)
        self.assertEqual(phased_white.power_bonus_eot, 0)
        self.assertNotIn(SANCTIFIED_CHARGE_EOT_KEY, non_creature.annotations)
        self.assertEqual(len(host.state.players["p1"].stats[SANCTIFIED_CHARGE_STATS_KEY]), 1)
        self.assertTrue(any(code == SANCTIFIED_CHARGE_EVENT for _, code, _, _ in host.state.events))

        # Cleanup expires all EOT bonuses and first strike.
        cleared = clear_sanctified_charge_eot(host, turn_sequence=4)
        self.assertEqual(cleared, 3)
        self.assertEqual(white_c.power_bonus_eot, 0)
        self.assertEqual(white_c.toughness_bonus_eot, 0)
        self.assertNotIn(SANCTIFIED_CHARGE_KEYWORD, white_c.annotations.get("keywords_eot", []))
        self.assertEqual(green_c.power_bonus_eot, 0)
        self.assertEqual(green_c.toughness_bonus_eot, 0)

    def test_sanctified_charge_locks_in_at_resolution_not_later_creatures(self) -> None:
        host = _make_host(turn_sequence=5)
        early = _FakeCard(
            ref="c-early",
            object_id="c-early",
            name="Early Soldier",
            type_line="Creature — Soldier",
            controller="p1",
            owner="p1",
            colors=("W",),
        )
        host.state.cards[early.ref] = early
        host.state.battlefield.append(early.ref)

        execute_sanctified_charge_color_anthem(
            host,
            SanctifiedChargeIntent(controller="p1", source_ref="sc-lock"),
        )
        # Creature enters AFTER resolution: unaffected (CR 611.2c).
        late = _FakeCard(
            ref="c-late",
            object_id="c-late",
            name="Late Soldier",
            type_line="Creature — Soldier",
            controller="p1",
            owner="p1",
            colors=("W",),
        )
        host.state.cards[late.ref] = late
        host.state.battlefield.append(late.ref)

        self.assertEqual(early.power_bonus_eot, 2)
        self.assertEqual(late.power_bonus_eot, 0)
        self.assertNotIn(SANCTIFIED_CHARGE_KEYWORD, late.annotations.get("keywords_eot", []))


if __name__ == "__main__":
    unittest.main()
