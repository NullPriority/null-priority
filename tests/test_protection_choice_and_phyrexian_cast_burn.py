"""Tests for Apostle's Blessing and Rage Extractor
(stem: protection_choice_and_phyrexian_cast_burn).
"""
from __future__ import annotations

import unittest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.protection_choice_and_phyrexian_cast_burn import (
    ApostlesBlessingChoiceHandler,
    RageExtractorChoiceHandler,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.protection_choice_and_phyrexian_cast_burn import (
    APOSTLES_BLESSING_ANNOTATION_KIND,
    APOSTLES_BLESSING_EVENT,
    APOSTLES_BLESSING_FIZZLE_EVENT,
    APOSTLES_BLESSING_OP,
    APOSTLES_BLESSING_STATS_KEY,
    PROTECTION_QUALITY_OPTIONS,
    RAGE_EXTRACTOR_EVENT,
    RAGE_EXTRACTOR_FIZZLE_EVENT,
    RAGE_EXTRACTOR_OP,
    RAGE_EXTRACTOR_STATS_KEY,
    ApostlesBlessingProtectionIntent,
    RageExtractorDamageIntent,
    bind_protection_choice_and_phyrexian_cast_burn_effect,
    can_pay_phyrexian_life,
    execute_protection_choice_and_phyrexian_cast_burn_intent,
    has_phyrexian_mana_symbol,
    mana_cost_colors,
    permanent_has_protection_from_source,
    phyrexian_mana_value,
    should_trigger_rage_extractor,
    spell_mana_value_for_rage_extractor,
)

CANDIDATE_DB_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)


@dataclass
class _FakeCardRecord:
    name: str
    type_line: str = ""
    oracle_text: str = ""
    mana_cost: str = ""
    mana_value: float | None = None
    keywords: tuple[str, ...] = ()
    colors: tuple[str, ...] = ()


class _FakeCardDB:
    def __init__(self, records: dict[str, _FakeCardRecord] | None = None) -> None:
        self._records = dict(records or {})

    def lookup(self, name: str) -> _FakeCardRecord | None:
        return self._records.get(name)


@dataclass
class _FakeCard:
    ref: str
    object_id: str
    printed_name: str
    owner: str
    controller: str
    zone: str
    type_line: str
    mana_cost: str = ""
    mana_value: int | None = None
    colors: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    oracle_text: str = ""
    attached_to: str | None = None
    marked_damage: int = 0
    loyalty: int | None = None
    defense: int | None = None
    tapped: bool = False
    phased_out: bool = False
    entered_battlefield_turn_sequence: int = 1


@dataclass
class _FakePlayerState:
    seat: str
    life: int = 20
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
    cards: dict[str, _FakeCard]
    turn_order: tuple[str, ...] = ("p1", "p2")
    turn_sequence: int = 1
    annotations: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class _FakeStackItem:
    stack_id: str
    ref: str
    controller: str
    label: str
    card_object_id: str
    source_object_id: str
    kind: str = "spell"
    targets: tuple[Any, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: Any = None


class _FakeHost:
    def __init__(
        self,
        state: _FakeGameState,
        records: dict[str, _FakeCardRecord] | None = None,
    ) -> None:
        self.state = state
        self.active_seats = state.turn_order
        self.card_db = _FakeCardDB(records)
        self.events: list[tuple[str, str, str, dict[str, Any]]] = []

    def _effective_card_data(self, card: _FakeCard) -> dict[str, Any]:
        return {
            "name": card.printed_name,
            "type_line": card.type_line,
            "oracle_text": card.oracle_text,
            "mana_cost": card.mana_cost,
            "mana_value": card.mana_value,
            "colors": card.colors,
            "keywords": card.keywords,
        }

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.events.append((actor, code, summary, dict(details or {})))


def _make_base_state() -> _FakeGameState:
    return _FakeGameState(
        players={
            "p1": _FakePlayerState(seat="p1", life=20),
            "p2": _FakePlayerState(seat="p2", life=20),
        },
        cards={},
        turn_order=("p1", "p2"),
        turn_sequence=3,
    )


class TestProtectionChoiceAndPhyrexianCastBurn(unittest.TestCase):
    def test_protection_choice_and_phyrexian_cast_burn_wire_specs_and_registry(self) -> None:
        registry = SemanticChoiceRegistry(())
        blessing_handler = ApostlesBlessingChoiceHandler()
        extractor_handler = RageExtractorChoiceHandler()
        registry.register(blessing_handler)
        registry.register(extractor_handler)
        self.assertIs(registry.handler_for_operation(APOSTLES_BLESSING_OP), blessing_handler)
        self.assertIs(registry.handler_for_operation(RAGE_EXTRACTOR_OP), extractor_handler)

        handlers = load_p2_wire_spec_handlers()
        face_names = {fn for h in handlers for fn in h.face_names}
        self.assertIn("Apostle's Blessing", face_names)
        self.assertIn("Rage Extractor", face_names)

    def test_compile_oracle_cards_against_candidate_db(self) -> None:
        if not CANDIDATE_DB_PATH.exists():
            self.skipTest("Pinned candidate287 DB unavailable")
        db = CardDatabase(CANDIDATE_DB_PATH)
        for name, expected_op in (
            ("Apostle's Blessing", APOSTLES_BLESSING_OP),
            ("Rage Extractor", RAGE_EXTRACTOR_OP),
        ):
            card = db.lookup(name)
            self.assertIsNotNone(card, f"Missing {name} in candidate DB")
            compiled = compile_oracle_card(card)
            nodes = compiled.faces[0].nodes
            self.assertEqual(len(nodes), 1, f"Unexpected node count for {name}")
            node = nodes[0]
            self.assertTrue(node.lowerable, f"{name} should be lowerable")
            self.assertEqual(node.effects[0]["op"], expected_op)

    def test_phyrexian_mana_cost_rulings_helpers(self) -> None:
        self.assertTrue(has_phyrexian_mana_symbol("{1}{W/P}"))
        self.assertTrue(has_phyrexian_mana_symbol("{4}{R/P}"))
        self.assertTrue(has_phyrexian_mana_symbol("{G/W/P}"))
        self.assertTrue(has_phyrexian_mana_symbol("{C/P}"))
        self.assertTrue(has_phyrexian_mana_symbol("{H}"))
        self.assertFalse(has_phyrexian_mana_symbol("{1}{W}"))
        self.assertFalse(has_phyrexian_mana_symbol("{2}{R}{G}"))

        self.assertEqual(phyrexian_mana_value("{1}{W/P}"), 2)
        self.assertEqual(phyrexian_mana_value("{4}{R/P}"), 5)
        self.assertEqual(phyrexian_mana_value("{U/P}{U/P}"), 2)
        self.assertEqual(phyrexian_mana_value("{X}{R/P}", x_value=3), 4)

        self.assertEqual(mana_cost_colors("{1}{W/P}"), ("W",))
        self.assertEqual(mana_cost_colors("{G/W/P}"), ("W", "G"))
        self.assertEqual(mana_cost_colors("{4}{R/P}"), ("R",))

        self.assertFalse(can_pay_phyrexian_life(1))
        self.assertFalse(can_pay_phyrexian_life(0))
        self.assertTrue(can_pay_phyrexian_life(2))
        self.assertFalse(can_pay_phyrexian_life(3, symbol_count=2))
        self.assertTrue(can_pay_phyrexian_life(4, symbol_count=2))

    def test_apostles_blessing_protection_from_artifacts_unattaches_equipment(self) -> None:
        state = _make_base_state()
        creature = _FakeCard(
            ref="c1",
            object_id="obj-c1",
            printed_name="Silver Knight",
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Creature — Human Knight",
            colors=("W",),
        )
        equipment = _FakeCard(
            ref="eq1",
            object_id="obj-eq1",
            printed_name="Trusty Sword",
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Artifact — Equipment",
            attached_to="c1",
        )
        red_aura = _FakeCard(
            ref="au1",
            object_id="obj-au1",
            printed_name="Flame Aura",
            owner="p2",
            controller="p2",
            zone="battlefield",
            type_line="Enchantment — Aura",
            mana_cost="{R}",
            colors=("R",),
            attached_to="c1",
        )
        state.cards = {"c1": creature, "eq1": equipment, "au1": red_aura}
        host = _FakeHost(state)

        item = _FakeStackItem(
            stack_id="s1",
            ref="stack-1",
            controller="p1",
            label="Apostle's Blessing",
            card_object_id="obj-ab",
            source_object_id="obj-ab",
            targets=("c1",),
        )
        bound = bind_protection_choice_and_phyrexian_cast_burn_effect(
            host,
            item,
            {"op": APOSTLES_BLESSING_OP, "player": "$controller"},
        )
        assert bound is not None
        handler = ApostlesBlessingChoiceHandler()
        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, PROTECTION_QUALITY_OPTIONS)

        comp = handler.complete(
            host,
            item,
            prep.continuation_effect,
            {"protection_quality": "artifacts"},
            actor="p1",
        )
        self.assertEqual(len(comp.intents), 1)
        intent = comp.intents[0]
        self.assertIsInstance(intent, ApostlesBlessingProtectionIntent)

        result = execute_protection_choice_and_phyrexian_cast_burn_intent(host, intent)
        self.assertTrue(result["resolved"])
        self.assertEqual(result["quality"], "artifacts")
        self.assertIsNone(equipment.attached_to)
        self.assertEqual(red_aura.attached_to, "c1")
        self.assertEqual(result["unattached_refs"], ["eq1"])
        self.assertTrue(permanent_has_protection_from_source(host, creature, equipment))
        self.assertFalse(permanent_has_protection_from_source(host, creature, red_aura))
        # Expires on next turn
        self.assertFalse(
            permanent_has_protection_from_source(host, creature, equipment, turn_sequence=4)
        )
        self.assertEqual(len(state.players["p1"].stats[APOSTLES_BLESSING_STATS_KEY]), 1)
        self.assertEqual(host.events[-1][1], APOSTLES_BLESSING_EVENT)
        self.assertEqual(state.annotations[-1]["kind"], APOSTLES_BLESSING_ANNOTATION_KIND)

    def test_apostles_blessing_color_choice_and_validation(self) -> None:
        state = _make_base_state()
        artifact = _FakeCard(
            ref="art1",
            object_id="obj-art1",
            printed_name="Solemn Relic",
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Artifact",
        )
        phyrexian_red = _FakeCard(
            ref="pr1",
            object_id="obj-pr1",
            printed_name="Red Phyrexian",
            owner="p2",
            controller="p2",
            zone="battlefield",
            type_line="Creature — Phyrexian",
            mana_cost="{2}{R/P}",
        )
        state.cards = {"art1": artifact, "pr1": phyrexian_red}
        host = _FakeHost(state)
        item = _FakeStackItem(
            stack_id="s2",
            ref="stack-2",
            controller="p1",
            label="Apostle's Blessing",
            card_object_id="obj-ab",
            source_object_id="obj-ab",
            targets=("art1",),
        )
        handler = ApostlesBlessingChoiceHandler()
        prep = handler.prepare(host, item, {"op": APOSTLES_BLESSING_OP, "controller": "p1"})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host,
                item,
                prep.continuation_effect,
                {"protection_quality": "red"},
                actor="p2",
            )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host,
                item,
                prep.continuation_effect,
                {"protection_quality": "colorless"},
                actor="p1",
            )
        comp = handler.complete(
            host,
            item,
            prep.continuation_effect,
            {"protection_quality": "red"},
            actor="p1",
        )
        execute_protection_choice_and_phyrexian_cast_burn_intent(host, comp.intents[0])
        self.assertTrue(permanent_has_protection_from_source(host, artifact, phyrexian_red))

    def test_apostles_blessing_illegal_target_fizzles_without_prompt(self) -> None:
        state = _make_base_state()
        opp_creature = _FakeCard(
            ref="oc1",
            object_id="obj-oc1",
            printed_name="Opponent Bear",
            owner="p2",
            controller="p2",
            zone="battlefield",
            type_line="Creature — Bear",
        )
        state.cards = {"oc1": opp_creature}
        host = _FakeHost(state)
        item = _FakeStackItem(
            stack_id="s3",
            ref="stack-3",
            controller="p1",
            label="Apostle's Blessing",
            card_object_id="obj-ab",
            source_object_id="obj-ab",
            targets=("oc1",),
        )
        handler = ApostlesBlessingChoiceHandler()
        prep = handler.prepare(host, item, {"op": APOSTLES_BLESSING_OP, "controller": "p1"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        result = execute_protection_choice_and_phyrexian_cast_burn_intent(
            host, prep.preparation_intents[0]
        )
        self.assertTrue(result["fizzled"])
        self.assertEqual(host.events[-1][1], APOSTLES_BLESSING_FIZZLE_EVENT)

    def test_rage_extractor_trigger_condition_and_damage_targets(self) -> None:
        state = _make_base_state()
        creature = _FakeCard(
            ref="cr1",
            object_id="obj-cr1",
            printed_name="Hill Giant",
            owner="p2",
            controller="p2",
            zone="battlefield",
            type_line="Creature — Giant",
        )
        pw = _FakeCard(
            ref="pw1",
            object_id="obj-pw1",
            printed_name="Example Walker",
            owner="p2",
            controller="p2",
            zone="battlefield",
            type_line="Legendary Planeswalker",
            loyalty=4,
        )
        battle = _FakeCard(
            ref="bt1",
            object_id="obj-bt1",
            printed_name="Example Siege",
            owner="p2",
            controller="p2",
            zone="battlefield",
            type_line="Battle — Siege",
            defense=5,
        )
        phyrexian_spell = _FakeCard(
            ref="sp1",
            object_id="obj-sp1",
            printed_name="Apostle's Blessing",
            owner="p1",
            controller="p1",
            zone="stack",
            type_line="Instant",
            mana_cost="{1}{W/P}",
        )
        normal_spell = _FakeCard(
            ref="sp2",
            object_id="obj-sp2",
            printed_name="Lightning Bolt",
            owner="p1",
            controller="p1",
            zone="stack",
            type_line="Instant",
            mana_cost="{R}",
        )
        state.cards = {
            "cr1": creature,
            "pw1": pw,
            "bt1": battle,
            "sp1": phyrexian_spell,
            "sp2": normal_spell,
        }
        host = _FakeHost(state)

        self.assertTrue(
            should_trigger_rage_extractor(
                host, controller="p1", caster="p1", spell_card=phyrexian_spell
            )
        )
        self.assertFalse(
            should_trigger_rage_extractor(
                host, controller="p1", caster="p2", spell_card=phyrexian_spell
            )
        )
        self.assertFalse(
            should_trigger_rage_extractor(
                host, controller="p1", caster="p1", spell_card=normal_spell
            )
        )
        self.assertEqual(spell_mana_value_for_rage_extractor(host, phyrexian_spell), 2)

        # Interactive target choice -> player
        item = _FakeStackItem(
            stack_id="tr1",
            ref="trigger-1",
            controller="p1",
            label="Rage Extractor",
            card_object_id="obj-re",
            source_object_id="obj-re",
            kind="trigger",
            context={"spell_ref": "sp1", "spell_mana_cost": "{1}{W/P}"},
        )
        bound = bind_protection_choice_and_phyrexian_cast_burn_effect(
            host,
            item,
            {"op": RAGE_EXTRACTOR_OP, "player": "$controller"},
        )
        assert bound is not None
        self.assertEqual(bound["damage_amount"], 2)
        handler = RageExtractorChoiceHandler()
        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host, item, prep.continuation_effect, {"damage_target": "p2"}, actor="p2"
            )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host, item, prep.continuation_effect, {"damage_target": "nonexistent"}, actor="p1"
            )
        comp = handler.complete(
            host, item, prep.continuation_effect, {"damage_target": "p2"}, actor="p1"
        )
        self.assertIsInstance(comp.intents[0], RageExtractorDamageIntent)
        res_p = execute_protection_choice_and_phyrexian_cast_burn_intent(host, comp.intents[0])
        self.assertTrue(res_p["resolved"])
        self.assertEqual(state.players["p2"].life, 18)

        # Creature, planeswalker, battle damage
        execute_protection_choice_and_phyrexian_cast_burn_intent(
            host,
            RageExtractorDamageIntent(
                controller="p1",
                source_ref="obj-re",
                spell_ref="sp1",
                spell_mana_cost="{1}{W/P}",
                damage_amount=3,
                target_ref="cr1",
                target_kind="permanent",
                target_legal=True,
                turn_sequence=3,
            ),
        )
        self.assertEqual(creature.marked_damage, 3)

        execute_protection_choice_and_phyrexian_cast_burn_intent(
            host,
            RageExtractorDamageIntent(
                controller="p1",
                source_ref="obj-re",
                spell_ref="sp1",
                spell_mana_cost="{1}{W/P}",
                damage_amount=2,
                target_ref="pw1",
                target_kind="permanent",
                target_legal=True,
                turn_sequence=3,
            ),
        )
        self.assertEqual(pw.loyalty, 2)

        execute_protection_choice_and_phyrexian_cast_burn_intent(
            host,
            RageExtractorDamageIntent(
                controller="p1",
                source_ref="obj-re",
                spell_ref="sp1",
                spell_mana_cost="{1}{W/P}",
                damage_amount=4,
                target_ref="bt1",
                target_kind="permanent",
                target_legal=True,
                turn_sequence=3,
            ),
        )
        self.assertEqual(battle.defense, 1)
        self.assertEqual(len(state.players["p1"].stats[RAGE_EXTRACTOR_STATS_KEY]), 4)
        self.assertEqual(host.events[-1][1], RAGE_EXTRACTOR_EVENT)

    def test_rage_extractor_illegal_target_fizzles(self) -> None:
        state = _make_base_state()
        host = _FakeHost(state)
        item = _FakeStackItem(
            stack_id="tr2",
            ref="trigger-2",
            controller="p1",
            label="Rage Extractor",
            card_object_id="obj-re",
            source_object_id="obj-re",
            kind="trigger",
            targets=("missing-ref",),
            context={"spell_mana_cost": "{4}{R/P}"},
        )
        handler = RageExtractorChoiceHandler()
        prep = handler.prepare(host, item, {"op": RAGE_EXTRACTOR_OP, "controller": "p1"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        res = execute_protection_choice_and_phyrexian_cast_burn_intent(
            host, prep.preparation_intents[0]
        )
        self.assertTrue(res["fizzled"])
        self.assertEqual(host.events[-1][1], RAGE_EXTRACTOR_FIZZLE_EVENT)


if __name__ == "__main__":
    unittest.main()
