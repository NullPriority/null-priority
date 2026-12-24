"""Tests for Divine Deflection and Gloom Surgeon."""
from __future__ import annotations

import unittest
from dataclasses import dataclass, field
from typing import Any

from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.semantic_choices.damage_redirect_shield_and_combat_damage_exile_mill import (
    DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_CHOICE_HANDLERS,
    DivineDeflectionChoiceHandler,
    GloomSurgeonChoiceHandler,
    register_damage_redirect_shield_and_combat_damage_exile_mill_choices,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.damage_redirect_shield_and_combat_damage_exile_mill import (
    DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_INTENT_TYPES,
    DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_OPS,
    DIVINE_DEFLECTION_CAPABILITY,
    DIVINE_DEFLECTION_DEALT_KEY,
    DIVINE_DEFLECTION_OP,
    DIVINE_DEFLECTION_SHIELDS_KEY,
    DivineDeflectionIntent,
    GLOOM_SURGEON_CAPABILITY,
    GLOOM_SURGEON_OP,
    GLOOM_SURGEON_STATS_KEY,
    GloomSurgeonIntent,
    active_divine_deflection_shields,
    apply_divine_deflection_prevention,
    bind_damage_redirect_shield_and_combat_damage_exile_mill_effect,
    execute_damage_redirect_shield_and_combat_damage_exile_mill_intent,
)


@dataclass
class _StubCard:
    ref: str
    printed_name: str
    controller: str
    owner: str = ""
    zone: str = "battlefield"
    type_line: str = "Creature — Human"
    marked_damage: int = 0
    tapped: bool = False
    phased_out: bool = False
    shroud: bool = False
    hexproof: bool = False
    keywords: tuple[str, ...] = ()
    annotations: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.owner:
            self.owner = self.controller
        if "type_line" not in self.annotations and self.type_line:
            self.annotations["type_line"] = self.type_line


@dataclass
class _StubPlayer:
    seat: str
    life: int = 20
    eliminated: bool = False
    has_lost: bool = False
    shroud: bool = False
    hexproof: bool = False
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
    players: dict[str, _StubPlayer]
    cards: dict[str, _StubCard]
    turn_sequence: int = 1
    annotations: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class _StubStackItem:
    stack_id: str
    ref: str
    controller: str
    label: str
    kind: str = "spell"
    card_object_id: str = ""
    source_object_id: str = ""
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: dict[str, int] | None = None


class _StubHost:
    def __init__(self, state: _StubState) -> None:
        self.state = state
        self.logs: list[tuple[str, str, str, dict[str, Any]]] = []

    def _effective_card_data(self, card: _StubCard) -> dict[str, Any]:
        return {"type_line": card.type_line, "name": card.printed_name}

    def _log(
        self, actor: str, code: str, summary: str, details: dict[str, Any]
    ) -> None:
        self.logs.append((actor, code, summary, details))


def _make_basic_host() -> _StubHost:
    p1 = _StubPlayer(seat="p1", life=20)
    p2 = _StubPlayer(seat="p2", life=20)
    p3 = _StubPlayer(seat="p3", life=20)
    c1 = _StubCard("c1", "Ally Bear", "p1", type_line="Creature — Bear")
    c2 = _StubCard("c2", "Enemy Angel", "p2", type_line="Creature — Angel")
    pw1 = _StubCard("pw1", "Ally Walker", "p1", type_line="Legendary Planeswalker")
    gs = _StubCard("gs1", "Gloom Surgeon", "p1", type_line="Creature — Spirit")
    p1.zones["library"] = ["lib1", "lib2", "lib3", "lib4", "lib5"]
    cards = {"c1": c1, "c2": c2, "pw1": pw1, "gs1": gs}
    for lib_ref in p1.zones["library"]:
        cards[lib_ref] = _StubCard(
            lib_ref, f"Card {lib_ref}", "p1", zone="library", type_line="Instant"
        )
    return _StubHost(
        _StubState(players={"p1": p1, "p2": p2, "p3": p3}, cards=cards, turn_sequence=3)
    )


class DivineDeflectionTests(unittest.TestCase):
    def test_divine_deflection_wire_spec_and_registry(self) -> None:
        handlers = [
            h
            for h in load_p2_wire_spec_handlers()
            if "Divine Deflection" in h.face_names
        ]
        self.assertEqual(len(handlers), 1)
        reg = SemanticChoiceRegistry(())
        register_damage_redirect_shield_and_combat_damage_exile_mill_choices(reg)
        self.assertIsNotNone(reg.handler_for_operation(DIVINE_DEFLECTION_OP))
        self.assertIn(DIVINE_DEFLECTION_OP, DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_OPS)
        self.assertIn(DivineDeflectionIntent, DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_INTENT_TYPES)
        self.assertEqual(
            DivineDeflectionChoiceHandler().capability, DIVINE_DEFLECTION_CAPABILITY
        )

    def test_divine_deflection_prepare_complete_and_bind(self) -> None:
        host = _make_basic_host()
        item = _StubStackItem(
            stack_id="s1",
            ref="dd1",
            controller="p1",
            label="Divine Deflection",
            context={"x_value": 4},
        )
        bound = bind_damage_redirect_shield_and_combat_damage_exile_mill_effect(
            host, item, {"op": DIVINE_DEFLECTION_OP}
        )
        self.assertIsNotNone(bound)
        assert bound is not None
        self.assertEqual(bound["x_value"], 4)
        handler = DivineDeflectionChoiceHandler()
        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        assert prep.request is not None
        self.assertIn("p2", prep.request.choice.legal_values)
        self.assertIn("c2", prep.request.choice.legal_values)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, prep.request, prep.continuation_effect, {"target_ref": "bad"})
        comp = handler.complete(host, prep.request, prep.continuation_effect, {"target_ref": "p2"})
        self.assertEqual(len(comp.intents), 1)
        self.assertTrue(
            execute_damage_redirect_shield_and_combat_damage_exile_mill_intent(host, comp.intents[0])
        )
        shields = active_divine_deflection_shields(host, "p1")
        self.assertEqual(len(shields), 1)
        self.assertEqual(shields[0]["remaining"], 4)
        self.assertEqual(shields[0]["target_ref"], "p2")

    def test_divine_deflection_illegal_target_on_resolve_no_shield(self) -> None:
        host = _make_basic_host()
        intent = DivineDeflectionIntent(
            controller="p1",
            source_ref="dd1",
            x_value=5,
            target_ref="c2",
            target_kind="permanent",
            had_target=True,
            target_illegal=True,
        )
        execute_damage_redirect_shield_and_combat_damage_exile_mill_intent(host, intent)
        self.assertEqual(active_divine_deflection_shields(host, "p1"), [])
        self.assertFalse(host.logs[-1][3]["resolved"])

    def test_divine_deflection_target_gains_shroud_after_resolution_still_deals(self) -> None:
        host = _make_basic_host()
        execute_damage_redirect_shield_and_combat_damage_exile_mill_intent(
            host,
            DivineDeflectionIntent(
                controller="p1", source_ref="dd1", x_value=3, target_ref="c2", target_kind="permanent"
            ),
        )
        # Ruling 80278: shroud gained after resolution does NOT prevent damage.
        host.state.cards["c2"].shroud = True
        res = apply_divine_deflection_prevention(
            host,
            "p1",
            [{"recipient_ref": "p1", "recipient_kind": "player", "amount": 5, "is_combat": True}],
        )
        self.assertEqual(res["total_prevented"], 3)
        self.assertEqual(res["total_dealt"], 3)
        self.assertEqual(res["event_results"][0]["excess_damage"], 2)
        self.assertEqual(host.state.cards["c2"].marked_damage, 3)
        dmg = res["damage_dealt"]
        self.assertIsNotNone(dmg)
        assert dmg is not None
        self.assertFalse(dmg["is_combat"])
        self.assertFalse(dmg["is_redirection"])
        self.assertFalse(dmg["original_source_characteristics_inherited"])
        self.assertFalse(dmg["target_legality_rechecked"])
        self.assertTrue(dmg["before_state_based_actions"])

    def test_divine_deflection_target_removed_still_prevents_but_deals_zero(self) -> None:
        host = _make_basic_host()
        execute_damage_redirect_shield_and_combat_damage_exile_mill_intent(
            host,
            DivineDeflectionIntent(
                controller="p1", source_ref="dd1", x_value=3, target_ref="c2", target_kind="permanent"
            ),
        )
        # Ruling 80280: creature leaves battlefield before prevention triggers.
        host.state.cards["c2"].zone = "graveyard"
        res = apply_divine_deflection_prevention(
            host,
            "p1",
            [{"recipient_ref": "p1", "recipient_kind": "player", "amount": 3, "is_combat": False}],
        )
        self.assertEqual(res["total_prevented"], 3)
        self.assertEqual(res["total_dealt"], 0)
        self.assertEqual(res["damage_dealt"]["reason"], "target_cannot_be_dealt_damage")

    def test_divine_deflection_multi_recipient_allocation_and_validation(self) -> None:
        host = _make_basic_host()
        execute_damage_redirect_shield_and_combat_damage_exile_mill_intent(
            host,
            DivineDeflectionIntent(
                controller="p1", source_ref="dd1", x_value=3, target_ref="p3", target_kind="player"
            ),
        )
        events = [
            {"recipient_ref": "p1", "recipient_kind": "player", "amount": 3, "is_combat": True, "source_ref": "s1"},
            {"recipient_ref": "c1", "recipient_kind": "creature", "recipient_controller": "p1", "amount": 3, "is_combat": True, "source_ref": "s2"},
            {"recipient_ref": "pw1", "recipient_kind": "planeswalker", "recipient_controller": "p1", "amount": 3, "is_combat": False, "source_ref": "s3"},
        ]
        # Invalid over-allocation fails closed.
        with self.assertRaises(SemanticNodeError):
            apply_divine_deflection_prevention(host, "p1", events, allocation={0: 2, 1: 2})
        # Valid split: 2 from player, 1 from creature, 0 from planeswalker (Ruling 80282 & 80286).
        res = apply_divine_deflection_prevention(host, "p1", events, allocation={0: 2, 1: 1, 2: 0})
        self.assertEqual(res["total_prevented"], 3)
        self.assertEqual(res["total_dealt"], 3)
        self.assertEqual(res["event_results"][0]["excess_damage"], 1)
        self.assertEqual(res["event_results"][1]["excess_damage"], 2)
        self.assertEqual(res["event_results"][2]["excess_damage"], 3)
        self.assertEqual(host.state.players["p3"].life, 17)
        self.assertEqual(len(host.state.players["p1"].stats[DIVINE_DEFLECTION_DEALT_KEY]), 1)
        self.assertEqual(len(host.state.players["p1"].stats[DIVINE_DEFLECTION_SHIELDS_KEY]), 1)

    def test_divine_deflection_shield_expires_next_turn(self) -> None:
        host = _make_basic_host()
        execute_damage_redirect_shield_and_combat_damage_exile_mill_intent(
            host,
            DivineDeflectionIntent(
                controller="p1", source_ref="dd1", x_value=2, target_ref="p2", target_kind="player", turn_sequence=3
            ),
        )
        host.state.turn_sequence = 4
        self.assertEqual(active_divine_deflection_shields(host, "p1"), [])


class GloomSurgeonTests(unittest.TestCase):
    def test_gloom_surgeon_wire_spec_and_registry(self) -> None:
        handlers = [
            h for h in load_p2_wire_spec_handlers() if "Gloom Surgeon" in h.face_names
        ]
        self.assertEqual(len(handlers), 1)
        reg = SemanticChoiceRegistry(())
        for h in DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_CHOICE_HANDLERS:
            reg.register(h)
        self.assertIsNotNone(reg.handler_for_operation(GLOOM_SURGEON_OP))
        self.assertIn(GLOOM_SURGEON_OP, DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_OPS)
        self.assertIn(GloomSurgeonIntent, DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_INTENT_TYPES)
        self.assertEqual(
            GloomSurgeonChoiceHandler().capability, GLOOM_SURGEON_CAPABILITY
        )

    def test_gloom_surgeon_prevents_combat_damage_and_exiles_top_library(self) -> None:
        host = _make_basic_host()
        handler = GloomSurgeonChoiceHandler()
        item = _StubStackItem(
            stack_id="s2",
            ref="gs1",
            controller="p1",
            label="Gloom Surgeon",
            kind="replacement",
            context={"damage_amount": 3, "damage_source_ref": "c2", "is_combat": True},
        )
        bound = bind_damage_redirect_shield_and_combat_damage_exile_mill_effect(
            host, item, {"op": GLOOM_SURGEON_OP}
        )
        assert bound is not None
        prep = handler.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        execute_damage_redirect_shield_and_combat_damage_exile_mill_intent(
            host, prep.preparation_intents[0]
        )
        rec = host.state.players["p1"].stats[GLOOM_SURGEON_STATS_KEY][-1]
        self.assertTrue(rec["applies"])
        self.assertEqual(rec["prevented_amount"], 3)
        self.assertEqual(rec["damage_dealt"], 0)
        self.assertEqual(rec["exiled_refs"], ("lib5", "lib4", "lib3"))
        self.assertEqual(rec["shortfall"], 0)
        self.assertEqual(host.state.players["p1"].zones["library"], ["lib1", "lib2"])
        self.assertEqual(host.state.players["p1"].zones["exile"], ["lib5", "lib4", "lib3"])
        self.assertEqual(host.state.cards["lib5"].zone, "exile")

    def test_gloom_surgeon_unpreventable_combat_damage_still_exiles(self) -> None:
        # Ruling 23076
        host = _make_basic_host()
        execute_damage_redirect_shield_and_combat_damage_exile_mill_intent(
            host,
            GloomSurgeonIntent(
                controller="p1",
                source_ref="gs1",
                damage_amount=2,
                damage_source_ref="c2",
                is_combat=True,
                damage_cant_be_prevented=True,
            ),
        )
        rec = host.state.players["p1"].stats[GLOOM_SURGEON_STATS_KEY][-1]
        self.assertTrue(rec["applies"])
        self.assertEqual(rec["prevented_amount"], 0)
        self.assertEqual(rec["damage_dealt"], 2)
        self.assertEqual(rec["exiled_count"], 2)
        self.assertEqual(rec["exiled_refs"], ("lib5", "lib4"))

    def test_gloom_surgeon_library_shortfall_still_prevents_all_combat_damage(self) -> None:
        # Ruling 23077
        host = _make_basic_host()
        host.state.players["p1"].zones["library"] = ["lib1", "lib2"]
        execute_damage_redirect_shield_and_combat_damage_exile_mill_intent(
            host,
            GloomSurgeonIntent(
                controller="p1",
                source_ref="gs1",
                damage_amount=5,
                damage_source_ref="c2",
                is_combat=True,
                damage_cant_be_prevented=False,
            ),
        )
        rec = host.state.players["p1"].stats[GLOOM_SURGEON_STATS_KEY][-1]
        self.assertTrue(rec["applies"])
        self.assertEqual(rec["prevented_amount"], 5)
        self.assertEqual(rec["damage_dealt"], 0)
        self.assertEqual(rec["exiled_count"], 2)
        self.assertEqual(rec["shortfall"], 3)
        self.assertEqual(host.state.players["p1"].zones["library"], [])

    def test_gloom_surgeon_ignores_noncombat_damage(self) -> None:
        host = _make_basic_host()
        execute_damage_redirect_shield_and_combat_damage_exile_mill_intent(
            host,
            GloomSurgeonIntent(
                controller="p1",
                source_ref="gs1",
                damage_amount=4,
                damage_source_ref="bolt",
                is_combat=False,
            ),
        )
        rec = host.state.players["p1"].stats[GLOOM_SURGEON_STATS_KEY][-1]
        self.assertFalse(rec["applies"])
        self.assertEqual(rec["prevented_amount"], 0)
        self.assertEqual(rec["damage_dealt"], 4)
        self.assertEqual(rec["exiled_count"], 0)
        self.assertEqual(len(host.state.players["p1"].zones["library"]), 5)


if __name__ == "__main__":
    unittest.main()
