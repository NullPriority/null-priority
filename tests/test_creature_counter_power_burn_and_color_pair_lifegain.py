"""Unit tests for Essence Backlash and Tablet of the Guilds semantic runtime,
choice handlers, and wire specs.
"""
from __future__ import annotations

import json
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from quorune.characteristic_evaluation import type_parts
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.semantic_choices.creature_counter_power_burn_and_color_pair_lifegain import (
    CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_CHOICE_HANDLERS,
    EssenceBacklashChoiceHandler,
    TabletOfTheGuildsCastLifegainHandler,
    TabletOfTheGuildsChooseColorsHandler,
    register_creature_counter_power_burn_and_color_pair_lifegain_choices,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.creature_counter_power_burn_and_color_pair_lifegain import (
    ESSENCE_BACKLASH_CAPABILITY,
    ESSENCE_BACKLASH_OP,
    ESSENCE_BACKLASH_STATS_KEY,
    TABLET_OF_THE_GUILDS_CAPABILITY,
    TABLET_OF_THE_GUILDS_CAST_OP,
    TABLET_OF_THE_GUILDS_CHOICE_STATS_KEY,
    TABLET_OF_THE_GUILDS_CHOOSE_OP,
    TABLET_OF_THE_GUILDS_STATS_KEY,
    EssenceBacklashIntent,
    TabletOfTheGuildsCastLifegainIntent,
    TabletOfTheGuildsChooseColorsIntent,
    bind_creature_counter_power_burn_and_color_pair_lifegain_effect,
    execute_creature_counter_power_burn_and_color_pair_lifegain_intent,
    get_tablet_chosen_colors,
    legal_creature_spell_targets,
    normalize_chosen_color_pair,
    resolve_creature_spell_power,
)


@dataclass
class _FakeCardRecord:
    name: str
    type_line: str
    oracle_text: str = ""
    power: str | None = None
    toughness: str | None = None
    colors: tuple[str, ...] | None = None
    mana_cost: str = ""


@dataclass
class _FakeCardInstance:
    object_id: str
    ref: str
    printed_name: str
    owner: str
    controller: str
    zone: str
    marked_damage: int = 0
    tapped: bool = False
    phased_out: bool = False
    entered_battlefield_turn_sequence: int | None = None
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _FakeStackItem:
    stack_id: str
    ref: str
    kind: str = "spell"
    controller: str = ""
    label: str = ""
    card_object_id: str = ""
    source_object_id: str = ""
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: Any = None


@dataclass
class _FakePlayerState:
    seat: str
    life: int = 20
    in_game: bool = True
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
class _FakeGameState:
    players: dict[str, _FakePlayerState]
    cards: dict[str, _FakeCardInstance] = field(default_factory=dict)
    stack: list[_FakeStackItem] = field(default_factory=list)
    turn_order: tuple[str, ...] = ("p1", "p2")
    annotations: list[dict[str, Any]] = field(default_factory=list)


class _FakeHost:
    def __init__(
        self,
        state: _FakeGameState,
        records: dict[str, _FakeCardRecord] | None = None,
    ) -> None:
        self.state = state
        self._records = records or {}
        self.logs: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logs.append((actor, code, summary, dict(details)))

    def _effective_card_data(self, card: _FakeCardInstance) -> _FakeCardRecord | None:
        return self._records.get(card.printed_name)

    def _type_parts(
        self, type_line: str
    ) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
        return type_parts(type_line)

    def card_record_for(self, card: _FakeCardInstance) -> _FakeCardRecord | None:
        return self._records.get(card.printed_name)


def _make_base_state() -> _FakeGameState:
    return _FakeGameState(
        players={
            "p1": _FakePlayerState(seat="p1", life=20),
            "p2": _FakePlayerState(seat="p2", life=20),
        },
        turn_order=("p1", "p2"),
    )


class CreatureCounterPowerBurnAndColorPairLifegainTests(unittest.TestCase):
    def test_wire_spec_and_choice_registry_load_cleanly(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        by_face = {name: h for h in handlers for name in h.face_names}
        self.assertIn("Essence Backlash", by_face)
        self.assertIn("Tablet of the Guilds", by_face)

        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "creature_counter_power_burn_and_color_pair_lifegain.json"
        )
        doc = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(len(doc["handlers"]), 2)
        self.assertEqual(doc["handlers"][0]["expected_node_count"], 1)
        self.assertEqual(doc["handlers"][1]["expected_node_count"], 2)

        registry = SemanticChoiceRegistry(())
        register_creature_counter_power_burn_and_color_pair_lifegain_choices(registry)
        self.assertEqual(
            registry.handler_for_operation(ESSENCE_BACKLASH_OP).capability,
            ESSENCE_BACKLASH_CAPABILITY,
        )
        self.assertEqual(
            registry.handler_for_operation(TABLET_OF_THE_GUILDS_CHOOSE_OP).capability,
            TABLET_OF_THE_GUILDS_CAPABILITY,
        )
        self.assertEqual(
            registry.handler_for_operation(TABLET_OF_THE_GUILDS_CAST_OP).capability,
            TABLET_OF_THE_GUILDS_CAPABILITY,
        )
        self.assertEqual(
            len(CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_CHOICE_HANDLERS), 3
        )

    def test_essence_backlash_counters_creature_and_burns_controller(self) -> None:
        state = _make_base_state()
        creature_card = _FakeCardInstance(
            object_id="obj-bear",
            ref="card-bear",
            printed_name="Rumbling Baloth",
            owner="p2",
            controller="p2",
            zone="stack",
        )
        state.cards[creature_card.object_id] = creature_card
        creature_item = _FakeStackItem(
            stack_id="stk-bear",
            ref="spell-bear",
            kind="spell",
            controller="p2",
            label="Rumbling Baloth",
            card_object_id=creature_card.object_id,
            source_object_id=creature_card.object_id,
        )
        backlash_item = _FakeStackItem(
            stack_id="stk-eb",
            ref="spell-eb",
            kind="spell",
            controller="p1",
            label="Essence Backlash",
            targets=("spell-bear",),
        )
        state.stack = [creature_item, backlash_item]
        host = _FakeHost(
            state,
            {
                "Rumbling Baloth": _FakeCardRecord(
                    name="Rumbling Baloth",
                    type_line="Creature — Beast",
                    power="4",
                    toughness="4",
                )
            },
        )

        handler = EssenceBacklashChoiceHandler()
        bound = bind_creature_counter_power_burn_and_color_pair_lifegain_effect(
            host, backlash_item, {"op": ESSENCE_BACKLASH_OP}
        )
        prep = handler.prepare(host, backlash_item, bound)
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        intent = prep.preparation_intents[0]
        assert isinstance(intent, EssenceBacklashIntent)
        self.assertTrue(intent.countered)
        self.assertEqual(intent.damage_dealt, 4)

        rec = execute_creature_counter_power_burn_and_color_pair_lifegain_intent(
            host, intent
        )
        self.assertTrue(rec["countered"])
        self.assertEqual(rec["damage_dealt"], 4)
        self.assertEqual(state.players["p2"].life, 16)
        self.assertNotIn(creature_item, state.stack)
        self.assertIn("card-bear", state.players["p2"].zones["graveyard"])
        self.assertEqual(creature_card.zone, "graveyard")
        self.assertEqual(len(state.players["p1"].stats[ESSENCE_BACKLASH_STATS_KEY]), 1)

    def test_essence_backlash_ignores_battlefield_power_modifiers(self) -> None:
        state = _make_base_state()
        card = _FakeCardInstance(
            object_id="obj-elf",
            ref="card-elf",
            printed_name="Llanowar Elves",
            owner="p2",
            controller="p2",
            zone="stack",
            annotations={
                "power_mod": 3,
                "anthem_power": 3,
                "battlefield_power_bonus": 3,
                "temp_pt_mods": [{"power": 3, "toughness": 3}],
            },
        )
        state.cards[card.object_id] = card
        creature_item = _FakeStackItem(
            stack_id="stk-elf",
            ref="spell-elf",
            kind="spell",
            controller="p2",
            label="Llanowar Elves",
            card_object_id=card.object_id,
            source_object_id=card.object_id,
            context={"power_mod": 3, "battlefield_power_bonus": 3},
        )
        state.stack = [creature_item]
        host = _FakeHost(
            state,
            {
                "Llanowar Elves": _FakeCardRecord(
                    name="Llanowar Elves",
                    type_line="Creature — Elf Druid",
                    power="1",
                    toughness="1",
                )
            },
        )
        # Ruling 2012-10-01: Collective Blessing / battlefield modifiers do NOT
        # affect a creature spell's power on the stack.
        self.assertEqual(resolve_creature_spell_power(host, creature_item), 1)

    def test_essence_backlash_targets_uncounterable_and_still_deals_damage(self) -> None:
        state = _make_base_state()
        card = _FakeCardInstance(
            object_id="obj-hydra",
            ref="card-hydra",
            printed_name="Loxodon Smiter",
            owner="p2",
            controller="p2",
            zone="stack",
        )
        state.cards[card.object_id] = card
        creature_item = _FakeStackItem(
            stack_id="stk-smiter",
            ref="spell-smiter",
            kind="spell",
            controller="p2",
            label="Loxodon Smiter",
            card_object_id=card.object_id,
            source_object_id=card.object_id,
        )
        backlash_item = _FakeStackItem(
            stack_id="stk-eb",
            ref="spell-eb",
            kind="spell",
            controller="p1",
            label="Essence Backlash",
        )
        state.stack = [creature_item, backlash_item]
        host = _FakeHost(
            state,
            {
                "Loxodon Smiter": _FakeCardRecord(
                    name="Loxodon Smiter",
                    type_line="Creature — Elephant Soldier",
                    oracle_text="This spell can't be countered.",
                    power="4",
                    toughness="4",
                )
            },
        )
        targets = legal_creature_spell_targets(host, exclude_ref="spell-eb")
        self.assertEqual(targets, ("spell-smiter",))

        handler = EssenceBacklashChoiceHandler()
        prep = handler.prepare(host, backlash_item, {"op": ESSENCE_BACKLASH_OP})
        self.assertIsNotNone(prep.request)
        comp = handler.complete(
            host,
            backlash_item,
            prep.continuation_effect,
            {"target_spell_ref": "spell-smiter"},
        )
        intent = comp.intents[0]
        rec = execute_creature_counter_power_burn_and_color_pair_lifegain_intent(
            host, intent
        )
        self.assertFalse(rec["countered"])
        self.assertTrue(rec["uncounterable"])
        self.assertEqual(rec["damage_dealt"], 4)
        self.assertIn(creature_item, state.stack)
        self.assertEqual(state.players["p2"].life, 16)

    def test_essence_backlash_uses_star_cda_power(self) -> None:
        state = _make_base_state()
        card = _FakeCardInstance(
            object_id="obj-goyf",
            ref="card-goyf",
            printed_name="Tarmogoyf",
            owner="p2",
            controller="p2",
            zone="stack",
            annotations={"cda_power": 5},
        )
        state.cards[card.object_id] = card
        creature_item = _FakeStackItem(
            stack_id="stk-goyf",
            ref="spell-goyf",
            kind="spell",
            controller="p2",
            label="Tarmogoyf",
            card_object_id=card.object_id,
            source_object_id=card.object_id,
        )
        state.stack = [creature_item]
        host = _FakeHost(
            state,
            {
                "Tarmogoyf": _FakeCardRecord(
                    name="Tarmogoyf",
                    type_line="Creature — Lhurgoyf",
                    power="*",
                    toughness="1+*",
                )
            },
        )
        self.assertEqual(resolve_creature_spell_power(host, creature_item), 5)

        backlash_item = _FakeStackItem(
            stack_id="stk-eb",
            ref="spell-eb",
            kind="spell",
            controller="p1",
            label="Essence Backlash",
            targets=("spell-goyf",),
        )
        handler = EssenceBacklashChoiceHandler()
        bound = bind_creature_counter_power_burn_and_color_pair_lifegain_effect(
            host, backlash_item, {"op": ESSENCE_BACKLASH_OP}
        )
        prep = handler.prepare(host, backlash_item, bound)
        rec = execute_creature_counter_power_burn_and_color_pair_lifegain_intent(
            host, prep.preparation_intents[0]
        )
        self.assertEqual(rec["damage_dealt"], 5)
        self.assertEqual(state.players["p2"].life, 15)

    def test_essence_backlash_illegal_or_noncreature_target_fizzles(self) -> None:
        state = _make_base_state()
        noncreature = _FakeCardInstance(
            object_id="obj-bolt",
            ref="card-bolt",
            printed_name="Lightning Bolt",
            owner="p2",
            controller="p2",
            zone="stack",
        )
        state.cards[noncreature.object_id] = noncreature
        bolt_item = _FakeStackItem(
            stack_id="stk-bolt",
            ref="spell-bolt",
            kind="spell",
            controller="p2",
            label="Lightning Bolt",
            card_object_id=noncreature.object_id,
            source_object_id=noncreature.object_id,
        )
        backlash_item = _FakeStackItem(
            stack_id="stk-eb",
            ref="spell-eb",
            kind="spell",
            controller="p1",
            label="Essence Backlash",
            targets=("spell-bolt",),
        )
        state.stack = [bolt_item, backlash_item]
        host = _FakeHost(
            state,
            {
                "Lightning Bolt": _FakeCardRecord(
                    name="Lightning Bolt",
                    type_line="Instant",
                )
            },
        )
        handler = EssenceBacklashChoiceHandler()
        prep = handler.prepare(
            host, backlash_item, {"op": ESSENCE_BACKLASH_OP, "target_spell_ref": "spell-bolt"}
        )
        rec = execute_creature_counter_power_burn_and_color_pair_lifegain_intent(
            host, prep.preparation_intents[0]
        )
        self.assertTrue(rec["target_illegal"])
        self.assertFalse(rec["countered"])
        self.assertEqual(rec["damage_dealt"], 0)
        self.assertEqual(state.players["p2"].life, 20)
        self.assertIn(bolt_item, state.stack)

    def test_tablet_rejects_duplicate_and_colorless_choices(self) -> None:
        state = _make_base_state()
        tablet = _FakeCardInstance(
            object_id="obj-tab",
            ref="card-tab",
            printed_name="Tablet of the Guilds",
            owner="p1",
            controller="p1",
            zone="battlefield",
        )
        state.cards[tablet.object_id] = tablet
        item = _FakeStackItem(
            stack_id="stk-tab",
            ref="card-tab",
            kind="spell",
            controller="p1",
            label="Tablet of the Guilds",
            card_object_id=tablet.object_id,
            source_object_id=tablet.object_id,
        )
        host = _FakeHost(state)
        handler = TabletOfTheGuildsChooseColorsHandler()

        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                host,
                item,
                {"op": TABLET_OF_THE_GUILDS_CHOOSE_OP, "chosen_colors": ["R", "R"]},
            )
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                host,
                item,
                {"op": TABLET_OF_THE_GUILDS_CHOOSE_OP, "chosen_colors": ["C", "R"]},
            )
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                host,
                item,
                {"op": TABLET_OF_THE_GUILDS_CHOOSE_OP, "chosen_colors": ["colorless", "U"]},
            )
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                host,
                item,
                {"op": TABLET_OF_THE_GUILDS_CHOOSE_OP, "chosen_colors": ["W"]},
            )
        self.assertEqual(normalize_chosen_color_pair(("white", "blue")), ("W", "U"))

    def test_tablet_choose_two_colors_and_cast_lifegain_zero_one_two_and_opponent(
        self,
    ) -> None:
        state = _make_base_state()
        tablet = _FakeCardInstance(
            object_id="obj-tab",
            ref="card-tab",
            printed_name="Tablet of the Guilds",
            owner="p1",
            controller="p1",
            zone="battlefield",
        )
        state.cards[tablet.object_id] = tablet
        tab_item = _FakeStackItem(
            stack_id="stk-tab",
            ref="card-tab",
            kind="spell",
            controller="p1",
            label="Tablet of the Guilds",
            card_object_id=tablet.object_id,
            source_object_id=tablet.object_id,
        )
        host = _FakeHost(state)

        choose_handler = TabletOfTheGuildsChooseColorsHandler()
        prep1 = choose_handler.prepare(host, tab_item, {"op": TABLET_OF_THE_GUILDS_CHOOSE_OP})
        self.assertIsNotNone(prep1.request)
        comp1 = choose_handler.complete(
            host, tab_item, prep1.continuation_effect, {"first_color": "U"}
        )
        self.assertEqual(len(comp1.prepend_effects), 1)
        prep2 = choose_handler.prepare(host, tab_item, comp1.prepend_effects[0])
        self.assertNotIn("U", prep2.request.choice.legal_values)
        comp2 = choose_handler.complete(
            host, tab_item, prep2.continuation_effect, {"second_color": "R"}
        )
        intent = comp2.intents[0]
        assert isinstance(intent, TabletOfTheGuildsChooseColorsIntent)
        execute_creature_counter_power_burn_and_color_pair_lifegain_intent(host, intent)
        self.assertEqual(get_tablet_chosen_colors(host, "p1", "card-tab"), ("U", "R"))
        self.assertEqual(
            state.players["p1"].stats[TABLET_OF_THE_GUILDS_CHOICE_STATS_KEY][0][
                "chosen_colors"
            ],
            ["U", "R"],
        )

        cast_handler = TabletOfTheGuildsCastLifegainHandler()
        # 1. Colorless spell -> 0 life
        p_col = cast_handler.prepare(
            host,
            tab_item,
            {
                "op": TABLET_OF_THE_GUILDS_CAST_OP,
                "controller": "p1",
                "source_ref": "card-tab",
                "caster": "p1",
                "spell_ref": "s-colorless",
                "spell_colors": [],
            },
        )
        r0 = execute_creature_counter_power_burn_and_color_pair_lifegain_intent(
            host, p_col.preparation_intents[0]
        )
        self.assertFalse(r0["triggered"])
        self.assertEqual(r0["life_gained"], 0)
        self.assertEqual(state.players["p1"].life, 20)

        # 2. Mono-red spell -> +1 life
        p_red = cast_handler.prepare(
            host,
            tab_item,
            {
                "op": TABLET_OF_THE_GUILDS_CAST_OP,
                "controller": "p1",
                "source_ref": "card-tab",
                "caster": "p1",
                "spell_ref": "s-red",
                "spell_colors": ["R"],
            },
        )
        r1 = execute_creature_counter_power_burn_and_color_pair_lifegain_intent(
            host, p_red.preparation_intents[0]
        )
        self.assertTrue(r1["triggered"])
        self.assertEqual(r1["life_gained"], 1)
        self.assertEqual(state.players["p1"].life, 21)

        # 3. Izzet (U/R) spell -> +2 life
        p_ur = cast_handler.prepare(
            host,
            tab_item,
            {
                "op": TABLET_OF_THE_GUILDS_CAST_OP,
                "controller": "p1",
                "source_ref": "card-tab",
                "caster": "p1",
                "spell_ref": "s-ur",
                "spell_colors": ["U", "R"],
            },
        )
        r2 = execute_creature_counter_power_burn_and_color_pair_lifegain_intent(
            host, p_ur.preparation_intents[0]
        )
        self.assertTrue(r2["triggered"])
        self.assertEqual(r2["life_gained"], 2)
        self.assertEqual(state.players["p1"].life, 23)

        # 4. Opponent casts U/R spell -> does NOT trigger
        p_opp = cast_handler.prepare(
            host,
            tab_item,
            {
                "op": TABLET_OF_THE_GUILDS_CAST_OP,
                "controller": "p1",
                "source_ref": "card-tab",
                "caster": "p2",
                "spell_ref": "s-opp-ur",
                "spell_colors": ["U", "R"],
            },
        )
        r_opp = execute_creature_counter_power_burn_and_color_pair_lifegain_intent(
            host, p_opp.preparation_intents[0]
        )
        self.assertFalse(r_opp["triggered"])
        self.assertEqual(state.players["p1"].life, 23)
        self.assertEqual(len(state.players["p1"].stats[TABLET_OF_THE_GUILDS_STATS_KEY]), 4)

    def test_essence_backlash_and_tablet_replay_determinism(self) -> None:
        def _run_scenario() -> tuple[int, int, list[dict[str, Any]], list[dict[str, Any]]]:
            state = _make_base_state()
            tablet = _FakeCardInstance(
                object_id="obj-tab",
                ref="card-tab",
                printed_name="Tablet of the Guilds",
                owner="p1",
                controller="p1",
                zone="battlefield",
            )
            state.cards[tablet.object_id] = tablet
            host = _FakeHost(state)
            execute_creature_counter_power_burn_and_color_pair_lifegain_intent(
                host,
                TabletOfTheGuildsChooseColorsIntent(
                    controller="p1",
                    source_ref="card-tab",
                    chosen_colors=("U", "R"),
                ),
            )
            execute_creature_counter_power_burn_and_color_pair_lifegain_intent(
                host,
                TabletOfTheGuildsCastLifegainIntent(
                    controller="p1",
                    source_ref="card-tab",
                    caster="p1",
                    spell_ref="spell-eb",
                    chosen_colors=("U", "R"),
                    spell_colors=("U", "R"),
                    matching_colors=("U", "R"),
                    life_gained=2,
                    triggered=True,
                ),
            )
            return (
                state.players["p1"].life,
                state.players["p2"].life,
                list(state.players["p1"].stats[TABLET_OF_THE_GUILDS_CHOICE_STATS_KEY]),
                list(state.players["p1"].stats[TABLET_OF_THE_GUILDS_STATS_KEY]),
            )

        self.assertEqual(_run_scenario(), _run_scenario())


if __name__ == "__main__":
    unittest.main()
