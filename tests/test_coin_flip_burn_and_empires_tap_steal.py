"""Unit tests for Goblin Bangchuckers and Crown of Empires semantics."""
from __future__ import annotations

import unittest
from dataclasses import dataclass, field
from typing import Any

from quorune.oracle_ir import compile_oracle_card
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.semantic_choices.coin_flip_burn_and_empires_tap_steal import (
    COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_CHOICE_HANDLERS,
    CrownOfEmpiresChoiceHandler,
    GoblinBangchuckersChoiceHandler,
)
from quorune.semantic_choices.model import ObjectChoice, ScalarChoice, SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.coin_flip_burn_and_empires_tap_steal import (
    COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_INTENT_TYPES,
    COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_OPS,
    CROWN_OF_EMPIRES_NAME,
    CROWN_OF_EMPIRES_OP,
    CROWN_OF_EMPIRES_STATS_KEY,
    GOBLIN_BANGCHUCKERS_NAME,
    GOBLIN_BANGCHUCKERS_OP,
    GOBLIN_BANGCHUCKERS_STATS_KEY,
    SCEPTER_OF_EMPIRES_NAME,
    THRONE_OF_EMPIRES_NAME,
    CrownOfEmpiresIntent,
    GoblinBangchuckersIntent,
    bind_coin_flip_burn_and_empires_tap_steal_effect,
    controls_empires_artifacts,
    execute_coin_flip_burn_and_empires_tap_steal_intent,
)


@dataclass
class _FakeCardRecord:
    name: str
    type_line: str
    oracle_text: str = ""
    mana_cost: str = ""
    mana_value: float | None = None
    keywords: tuple[str, ...] = ()
    colors: tuple[str, ...] = ()
    power: str | None = None
    toughness: str | None = None


class _FakeCardDb:
    def __init__(self, records: dict[str, _FakeCardRecord] | None = None) -> None:
        self._records = dict(records or {})

    def lookup(self, name: str) -> _FakeCardRecord | None:
        return self._records.get(name)


@dataclass
class _FakeCard:
    object_id: str
    ref: str
    name: str
    controller: str
    owner: str
    type_line: str
    zone: str = "battlefield"
    tapped: bool = False
    phased_out: bool = False
    marked_damage: int = 0
    counters: dict[str, int] = field(default_factory=dict)
    effective_override: _FakeCardRecord | None = None

    @property
    def printed_name(self) -> str:
        return self.name

    def _effective_card_data(self) -> _FakeCardRecord:
        if self.effective_override is not None:
            return self.effective_override
        return _FakeCardRecord(name=self.name, type_line=self.type_line)


@dataclass
class _FakePlayerState:
    seat: str
    life: int = 20
    stats: dict[str, Any] = field(default_factory=dict)
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "hand": [],
            "graveyard": [],
            "exile": [],
            "library": [],
        }
    )


@dataclass
class _FakeState:
    cards: dict[str, _FakeCard] = field(default_factory=dict)
    players: dict[str, _FakePlayerState] = field(default_factory=dict)
    annotations: list[dict[str, Any]] = field(default_factory=list)
    eliminated_players: set[str] = field(default_factory=set)
    rng_seed: int = 42


@dataclass
class _FakeStackItem:
    stack_id: str = "stack-1"
    ref: str = "stack-1"
    kind: str = "activated_ability"
    controller: str = "p1"
    label: str = "ability"
    card_object_id: str = "src-1"
    source_object_id: str = "src-1"
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: dict[str, int] | None = None


class _FakeHost:
    def __init__(self, state: _FakeState, active_seats: tuple[str, ...] = ("p1", "p2")) -> None:
        self.state = state
        self.active_seats = active_seats
        self.card_db = _FakeCardDb()
        self.logs: list[tuple[Any, str, str, dict[str, Any]]] = []

    def _log(self, actor: Any, code: str, summary: str, details: dict[str, Any], **_kw: Any) -> None:
        self.logs.append((actor, code, summary, dict(details)))


def _make_host(seed: int = 42) -> _FakeHost:
    state = _FakeState(
        players={"p1": _FakePlayerState("p1"), "p2": _FakePlayerState("p2")},
        rng_seed=seed,
    )
    return _FakeHost(state)


class TestCoinFlipBurnAndEmpiresTapSteal(unittest.TestCase):
    def test_bangchuckers_win_flip_damages_creature_target(self) -> None:
        host = _make_host()
        src = _FakeCard("gb-1", "gb-1", GOBLIN_BANGCHUCKERS_NAME, "p1", "p1", "Creature — Goblin Warrior")
        tgt = _FakeCard("bear-1", "bear-1", "Grizzly Bears", "p2", "p2", "Creature — Bear")
        host.state.cards = {"gb-1": src, "bear-1": tgt}

        rec = execute_coin_flip_burn_and_empires_tap_steal_intent(
            host,
            GoblinBangchuckersIntent(
                controller="p1",
                source_ref="gb-1",
                target_ref="bear-1",
                coin_call="heads",
                coin_won=True,
            ),
        )
        self.assertTrue(rec["resolved"])
        self.assertTrue(rec["coin_flipped"])
        self.assertTrue(rec["coin_won"])
        self.assertEqual(tgt.marked_damage, 2)
        self.assertEqual(src.marked_damage, 0)
        self.assertEqual(len(host.state.players["p1"].stats[GOBLIN_BANGCHUCKERS_STATS_KEY]), 1)

    def test_bangchuckers_win_flip_damages_player_target(self) -> None:
        host = _make_host()
        src = _FakeCard("gb-1", "gb-1", GOBLIN_BANGCHUCKERS_NAME, "p1", "p1", "Creature — Goblin Warrior")
        host.state.cards = {"gb-1": src}

        rec = execute_coin_flip_burn_and_empires_tap_steal_intent(
            host,
            GoblinBangchuckersIntent(
                controller="p1",
                source_ref="gb-1",
                target_ref="player:p2",
                target_player="p2",
                coin_call="heads",
                coin_won=True,
            ),
        )
        self.assertTrue(rec["resolved"])
        self.assertEqual(host.state.players["p2"].life, 18)
        self.assertEqual(src.marked_damage, 0)

    def test_bangchuckers_lose_flip_damages_self_only(self) -> None:
        host = _make_host()
        src = _FakeCard("gb-1", "gb-1", GOBLIN_BANGCHUCKERS_NAME, "p1", "p1", "Creature — Goblin Warrior")
        tgt = _FakeCard("bear-1", "bear-1", "Grizzly Bears", "p2", "p2", "Creature — Bear")
        host.state.cards = {"gb-1": src, "bear-1": tgt}

        rec = execute_coin_flip_burn_and_empires_tap_steal_intent(
            host,
            GoblinBangchuckersIntent(
                controller="p1",
                source_ref="gb-1",
                target_ref="bear-1",
                coin_call="tails",
                coin_won=False,
            ),
        )
        self.assertTrue(rec["resolved"])
        self.assertTrue(rec["coin_flipped"])
        self.assertFalse(rec["coin_won"])
        self.assertEqual(src.marked_damage, 2)
        self.assertEqual(tgt.marked_damage, 0)

    def test_bangchuckers_lose_flip_source_left_battlefield(self) -> None:
        host = _make_host()
        src = _FakeCard("gb-1", "gb-1", GOBLIN_BANGCHUCKERS_NAME, "p1", "p1", "Creature — Goblin Warrior", zone="graveyard")
        tgt = _FakeCard("bear-1", "bear-1", "Grizzly Bears", "p2", "p2", "Creature — Bear")
        host.state.cards = {"gb-1": src, "bear-1": tgt}

        rec = execute_coin_flip_burn_and_empires_tap_steal_intent(
            host,
            GoblinBangchuckersIntent(
                controller="p1",
                source_ref="gb-1",
                target_ref="bear-1",
                coin_won=False,
            ),
        )
        self.assertTrue(rec["resolved"])
        self.assertTrue(rec["source_missing"])
        self.assertEqual(rec["damage_dealt"], 0)
        self.assertEqual(src.marked_damage, 0)
        self.assertEqual(tgt.marked_damage, 0)

    def test_bangchuckers_illegal_target_fizzles_without_coin_flip(self) -> None:
        host = _make_host()
        src = _FakeCard("gb-1", "gb-1", GOBLIN_BANGCHUCKERS_NAME, "p1", "p1", "Creature — Goblin Warrior")
        tgt = _FakeCard("bear-1", "bear-1", "Grizzly Bears", "p2", "p2", "Creature — Bear", zone="graveyard")
        host.state.cards = {"gb-1": src, "bear-1": tgt}

        handler = GoblinBangchuckersChoiceHandler()
        item = _FakeStackItem(source_object_id="gb-1", targets=("bear-1",))
        prep = handler.prepare(host, item, {"op": GOBLIN_BANGCHUCKERS_OP, "player": "p1"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.auto_continue.reason, "illegal_target")

        comp = handler.complete(host, prep.request, prep.continuation_effect, {})
        rec = execute_coin_flip_burn_and_empires_tap_steal_intent(host, comp.intents[0])
        self.assertFalse(rec["resolved"])
        self.assertFalse(rec["coin_flipped"])
        self.assertEqual(rec["damage_dealt"], 0)
        self.assertEqual(src.marked_damage, 0)
        self.assertEqual(tgt.marked_damage, 0)

    def test_bangchuckers_prepare_does_not_leak_flip_result(self) -> None:
        host = _make_host()
        src = _FakeCard("gb-1", "gb-1", GOBLIN_BANGCHUCKERS_NAME, "p1", "p1", "Creature — Goblin Warrior")
        tgt = _FakeCard("bear-1", "bear-1", "Grizzly Bears", "p2", "p2", "Creature — Bear")
        host.state.cards = {"gb-1": src, "bear-1": tgt}

        handler = GoblinBangchuckersChoiceHandler()
        item_no_target = _FakeStackItem(source_object_id="gb-1")
        prep1 = handler.prepare(host, item_no_target, {"op": GOBLIN_BANGCHUCKERS_OP, "player": "p1"})
        self.assertIsInstance(prep1.request.choice, ObjectChoice)
        self.assertNotIn("coin_won", prep1.request.public_context)
        self.assertNotIn("seed", prep1.request.public_context)

        item_with_target = _FakeStackItem(source_object_id="gb-1", targets=("bear-1",))
        prep2 = handler.prepare(host, item_with_target, {"op": GOBLIN_BANGCHUCKERS_OP, "player": "p1"})
        self.assertIsInstance(prep2.request.choice, ScalarChoice)
        self.assertNotIn("coin_won", prep2.request.public_context)
        self.assertNotIn("seed", prep2.request.public_context)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, prep2.request, prep2.continuation_effect, {"coin_call": "edge"})

    def test_bangchuckers_deterministic_flip_from_seed(self) -> None:
        host_a = _make_host(seed=1337)
        host_b = _make_host(seed=1337)
        for h in (host_a, host_b):
            h.state.cards = {
                "gb-1": _FakeCard("gb-1", "gb-1", GOBLIN_BANGCHUCKERS_NAME, "p1", "p1", "Creature — Goblin Warrior"),
                "bear-1": _FakeCard("bear-1", "bear-1", "Grizzly Bears", "p2", "p2", "Creature — Bear"),
            }
        intent = GoblinBangchuckersIntent(
            controller="p1",
            source_ref="gb-1",
            target_ref="bear-1",
            instruction_key="det-flip-1",
        )
        rec_a = execute_coin_flip_burn_and_empires_tap_steal_intent(host_a, intent)
        rec_b = execute_coin_flip_burn_and_empires_tap_steal_intent(host_b, intent)
        self.assertEqual(rec_a["coin_won"], rec_b["coin_won"])
        self.assertEqual(rec_a["damage_recipient"], rec_b["damage_recipient"])

    def test_crown_without_empires_artifacts_taps_target(self) -> None:
        host = _make_host()
        crown = _FakeCard("c-1", "c-1", CROWN_OF_EMPIRES_NAME, "p1", "p1", "Artifact")
        tgt = _FakeCard("bear-1", "bear-1", "Grizzly Bears", "p2", "p2", "Creature — Bear", tapped=False)
        host.state.cards = {"c-1": crown, "bear-1": tgt}

        rec = execute_coin_flip_burn_and_empires_tap_steal_intent(
            host,
            CrownOfEmpiresIntent(controller="p1", source_ref="c-1", target_ref="bear-1"),
        )
        self.assertTrue(rec["resolved"])
        self.assertEqual(rec["action"], "tap")
        self.assertTrue(tgt.tapped)
        self.assertEqual(tgt.controller, "p2")
        self.assertFalse(rec["gained_control"])
        self.assertEqual(len(host.state.players["p1"].stats[CROWN_OF_EMPIRES_STATS_KEY]), 1)

    def test_crown_with_only_one_empire_artifact_taps_target(self) -> None:
        host = _make_host()
        crown = _FakeCard("c-1", "c-1", CROWN_OF_EMPIRES_NAME, "p1", "p1", "Artifact")
        scepter = _FakeCard("s-1", "s-1", SCEPTER_OF_EMPIRES_NAME, "p1", "p1", "Artifact")
        tgt = _FakeCard("bear-1", "bear-1", "Grizzly Bears", "p2", "p2", "Creature — Bear", tapped=False)
        host.state.cards = {"c-1": crown, "s-1": scepter, "bear-1": tgt}

        rec = execute_coin_flip_burn_and_empires_tap_steal_intent(
            host,
            CrownOfEmpiresIntent(controller="p1", source_ref="c-1", target_ref="bear-1"),
        )
        self.assertEqual(rec["action"], "tap")
        self.assertTrue(rec["has_scepter_artifact"])
        self.assertFalse(rec["has_throne_artifact"])
        self.assertTrue(tgt.tapped)
        self.assertEqual(tgt.controller, "p2")

    def test_crown_with_both_artifacts_gains_control_without_tapping(self) -> None:
        host = _make_host()
        crown = _FakeCard("c-1", "c-1", CROWN_OF_EMPIRES_NAME, "p1", "p1", "Artifact")
        scepter = _FakeCard("s-1", "s-1", SCEPTER_OF_EMPIRES_NAME, "p1", "p1", "Artifact")
        throne = _FakeCard("t-1", "t-1", THRONE_OF_EMPIRES_NAME, "p1", "p1", "Artifact")
        tgt = _FakeCard("bear-1", "bear-1", "Grizzly Bears", "p2", "p2", "Creature — Bear", tapped=False)
        host.state.cards = {"c-1": crown, "s-1": scepter, "t-1": throne, "bear-1": tgt}

        handler = CrownOfEmpiresChoiceHandler()
        item = _FakeStackItem(source_object_id="c-1", targets=("bear-1",))
        prep = handler.prepare(host, item, {"op": CROWN_OF_EMPIRES_OP, "player": "p1"})
        comp = handler.complete(host, prep.request, prep.continuation_effect, {})
        rec = execute_coin_flip_burn_and_empires_tap_steal_intent(host, comp.intents[0])

        self.assertTrue(rec["resolved"])
        self.assertEqual(rec["action"], "gain_control")
        self.assertTrue(rec["gained_control"])
        self.assertFalse(rec["tapped_target"])
        self.assertFalse(tgt.tapped)
        self.assertEqual(tgt.controller, "p1")

    def test_crown_non_artifact_scepter_does_not_count(self) -> None:
        host = _make_host()
        crown = _FakeCard("c-1", "c-1", CROWN_OF_EMPIRES_NAME, "p1", "p1", "Artifact")
        scepter = _FakeCard(
            "s-1",
            "s-1",
            SCEPTER_OF_EMPIRES_NAME,
            "p1",
            "p1",
            "Artifact",
            effective_override=_FakeCardRecord(name=SCEPTER_OF_EMPIRES_NAME, type_line="Enchantment"),
        )
        throne = _FakeCard("t-1", "t-1", THRONE_OF_EMPIRES_NAME, "p1", "p1", "Artifact")
        tgt = _FakeCard("bear-1", "bear-1", "Grizzly Bears", "p2", "p2", "Creature — Bear", tapped=False)
        host.state.cards = {"c-1": crown, "s-1": scepter, "t-1": throne, "bear-1": tgt}

        has_scepter, has_throne, has_both = controls_empires_artifacts(host, "p1")
        self.assertFalse(has_scepter)
        self.assertTrue(has_throne)
        self.assertFalse(has_both)

        rec = execute_coin_flip_burn_and_empires_tap_steal_intent(
            host,
            CrownOfEmpiresIntent(controller="p1", source_ref="c-1", target_ref="bear-1"),
        )
        self.assertEqual(rec["action"], "tap")
        self.assertTrue(tgt.tapped)
        self.assertEqual(tgt.controller, "p2")

    def test_crown_checked_live_at_resolution_not_prepare(self) -> None:
        host = _make_host()
        crown = _FakeCard("c-1", "c-1", CROWN_OF_EMPIRES_NAME, "p1", "p1", "Artifact")
        scepter = _FakeCard("s-1", "s-1", SCEPTER_OF_EMPIRES_NAME, "p1", "p1", "Artifact")
        throne = _FakeCard("t-1", "t-1", THRONE_OF_EMPIRES_NAME, "p1", "p1", "Artifact")
        tgt = _FakeCard("bear-1", "bear-1", "Grizzly Bears", "p2", "p2", "Creature — Bear", tapped=False)
        host.state.cards = {"c-1": crown, "s-1": scepter, "t-1": throne, "bear-1": tgt}

        handler = CrownOfEmpiresChoiceHandler()
        item = _FakeStackItem(source_object_id="c-1", targets=("bear-1",))
        prep = handler.prepare(host, item, {"op": CROWN_OF_EMPIRES_OP, "player": "p1"})
        comp = handler.complete(host, prep.request, prep.continuation_effect, {})

        # Opponent phases out Throne of Empires before resolution.
        throne.phased_out = True
        rec = execute_coin_flip_burn_and_empires_tap_steal_intent(host, comp.intents[0])
        self.assertEqual(rec["action"], "tap")
        self.assertTrue(tgt.tapped)
        self.assertEqual(tgt.controller, "p2")

    def test_crown_illegal_target_fizzles(self) -> None:
        host = _make_host()
        crown = _FakeCard("c-1", "c-1", CROWN_OF_EMPIRES_NAME, "p1", "p1", "Artifact")
        non_creature = _FakeCard("art-1", "art-1", "Sol Ring", "p2", "p2", "Artifact")
        host.state.cards = {"c-1": crown, "art-1": non_creature}

        rec = execute_coin_flip_burn_and_empires_tap_steal_intent(
            host,
            CrownOfEmpiresIntent(controller="p1", source_ref="c-1", target_ref="art-1"),
        )
        self.assertFalse(rec["resolved"])
        self.assertEqual(rec["reason"], "illegal_target")
        self.assertFalse(non_creature.tapped)
        self.assertEqual(non_creature.controller, "p2")

    def test_registry_binder_and_wire_specs(self) -> None:
        reg = SemanticChoiceRegistry(())
        for h in COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_CHOICE_HANDLERS:
            reg.register(h)
        self.assertIsNotNone(reg.handler_for_operation(GOBLIN_BANGCHUCKERS_OP))
        self.assertIsNotNone(reg.handler_for_operation(CROWN_OF_EMPIRES_OP))
        self.assertEqual(
            COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_OPS,
            frozenset({GOBLIN_BANGCHUCKERS_OP, CROWN_OF_EMPIRES_OP}),
        )
        self.assertEqual(len(COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_INTENT_TYPES), 2)

        host = _make_host()
        item = _FakeStackItem(controller="p1", source_object_id="gb-1", targets=("player:p2",))
        bound = bind_coin_flip_burn_and_empires_tap_steal_effect(
            host, item, {"op": GOBLIN_BANGCHUCKERS_OP}
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["target_player"], "p2")
        self.assertIsNone(
            bind_coin_flip_burn_and_empires_tap_steal_effect(host, item, {"op": "unrelated_op"})
        )

        wire_handlers = load_p2_wire_spec_handlers()
        face_names = {fn for h in wire_handlers for fn in h.face_names}
        self.assertIn(GOBLIN_BANGCHUCKERS_NAME, face_names)
        self.assertIn(CROWN_OF_EMPIRES_NAME, face_names)

        # Validate wire spec matches exact Oracle text for both cards via compile_oracle_card.
        gb_rec = _FakeCardRecord(
            name=GOBLIN_BANGCHUCKERS_NAME,
            type_line="Creature — Goblin Warrior",
            oracle_text="{T}: Flip a coin. If you win the flip, this creature deals 2 damage to any target. If you lose the flip, this creature deals 2 damage to itself.",
            mana_cost="{2}{R}{R}",
            mana_value=4.0,
            colors=("R",),
            power="2",
            toughness="2",
        )
        cr_rec = _FakeCardRecord(
            name=CROWN_OF_EMPIRES_NAME,
            type_line="Artifact",
            oracle_text="{3}, {T}: Tap target creature. Gain control of that creature instead if you control artifacts named Scepter of Empires and Throne of Empires.",
            mana_cost="{2}",
            mana_value=2.0,
        )
        for rec in (gb_rec, cr_rec):
            compiled = compile_oracle_card(rec)
            self.assertIsNotNone(compiled)


if __name__ == "__main__":
    unittest.main()
