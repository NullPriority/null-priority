"""Unit tests for Rage of Purphoros and Hubris semantic runtime, choice
handlers, and wire specs.
"""
from __future__ import annotations

import json
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.characteristic_evaluation import type_parts
from quorune.oracle_ir import compile_oracle_card
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.rules.capabilities import (
    DEFAULT_CAPABILITY_REGISTRY,
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices.model import (
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.no_regen_scry_burn_and_aura_bounce import (
    HubrisChoiceHandler,
    RageOfPurphorosChoiceHandler,
    register_no_regen_scry_burn_and_aura_bounce_choices,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.no_regen_scry_burn_and_aura_bounce import (
    HUBRIS_CAPABILITY,
    HUBRIS_NAME,
    HUBRIS_OP,
    RAGE_OF_PURPHOROS_CAPABILITY,
    RAGE_OF_PURPHOROS_NAME,
    RAGE_OF_PURPHOROS_OP,
    HubrisIntent,
    RageOfPurphorosIntent,
    attached_aura_refs,
    bind_no_regen_scry_burn_and_aura_bounce_effect,
    execute_no_regen_scry_burn_and_aura_bounce_intent,
    is_legal_creature_target,
    is_rage_of_purphoros_regen_prohibited,
)

_PINNED_CATALOG_RECEIPT = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\receipt.json"
)
_PINNED_CARDS_SQLITE = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)


def _resolve_pinned_db() -> CardDatabase:
    if _PINNED_CATALOG_RECEIPT.exists():
        receipt = json.loads(_PINNED_CATALOG_RECEIPT.read_text(encoding="utf-8"))
        for key in ("db_path", "sqlite_path", "catalog_path", "path"):
            val = receipt.get(key)
            if val and Path(val).exists():
                return CardDatabase(Path(val))
    return CardDatabase(_PINNED_CARDS_SQLITE)


@dataclass
class _FakeCard:
    ref: str
    name: str
    type_line: str
    owner: str
    controller: str
    zone: str = "battlefield"
    damage: int = 0
    counters: dict[str, int] = field(default_factory=dict)
    attached_to: str | None = None
    attachments: list[str] = field(default_factory=list)
    is_token: bool = False
    phased_out: bool = False
    incarnation: str = ""

    def __post_init__(self) -> None:
        if not self.incarnation:
            self.incarnation = f"{self.ref}:1"


@dataclass
class _FakeEvent:
    actor: str
    code: str
    summary: str
    details: dict[str, Any]


@dataclass
class _FakeState:
    cards: dict[str, _FakeCard] = field(default_factory=dict)
    players: dict[str, dict[str, Any]] = field(default_factory=dict)
    hands: dict[str, list[str]] = field(default_factory=dict)
    libraries: dict[str, list[str]] = field(default_factory=dict)
    annotations: dict[str, Any] = field(default_factory=dict)
    turn_sequence: int = 1
    events: list[_FakeEvent] = field(default_factory=list)

    def _effective_card_data(self, card: _FakeCard) -> dict[str, Any]:
        return {
            "name": card.name,
            "type_line": card.type_line,
            "owner": card.owner,
            "controller": card.controller,
            "zone": card.zone,
            "phased_out": card.phased_out,
        }

    def _type_parts(self, type_line: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
        return type_parts(type_line)

    def emit(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.events.append(_FakeEvent(actor=actor, code=code, summary=summary, details=dict(details)))

    def log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.emit(actor, code, summary, details)


@dataclass
class _FakeItem:
    ref: str
    controller: str
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: Any = None


def _make_base_state() -> _FakeState:
    return _FakeState(
        cards={
            "c_bear": _FakeCard(
                ref="c_bear",
                name="Grizzly Bears",
                type_line="Creature — Bear",
                owner="p2",
                controller="p2",
            ),
            "c_other": _FakeCard(
                ref="c_other",
                name="Hill Giant",
                type_line="Creature — Giant",
                owner="p3",
                controller="p3",
            ),
            "c_phased": _FakeCard(
                ref="c_phased",
                name="Phased Drake",
                type_line="Creature — Drake",
                owner="p2",
                controller="p2",
                phased_out=True,
            ),
            "a_buff": _FakeCard(
                ref="a_buff",
                name="Giant Strength",
                type_line="Enchantment — Aura",
                owner="p1",
                controller="p1",
                attached_to="c_bear",
            ),
            "a_curse": _FakeCard(
                ref="a_curse",
                name="Pacifism",
                type_line="Enchantment — Aura",
                owner="p3",
                controller="p3",
                attached_to="c_bear",
            ),
            "eq_sword": _FakeCard(
                ref="eq_sword",
                name="Short Sword",
                type_line="Artifact — Equipment",
                owner="p2",
                controller="p2",
                attached_to="c_bear",
            ),
            "c_token": _FakeCard(
                ref="c_token",
                name="Soldier Token",
                type_line="Creature — Soldier",
                owner="p2",
                controller="p2",
                is_token=True,
            ),
            "a_on_token": _FakeCard(
                ref="a_on_token",
                name="Rancor",
                type_line="Enchantment — Aura",
                owner="p1",
                controller="p1",
                attached_to="c_token",
            ),
        },
        players={
            "p1": {"life": 40},
            "p2": {"life": 40},
            "p3": {"life": 40},
        },
        hands={"p1": [], "p2": [], "p3": []},
        libraries={"p1": ["lib_top", "lib_second"], "p2": ["opp_top"], "p3": []},
        turn_sequence=3,
    )


def _registry_with_handlers() -> SemanticChoiceRegistry:
    reg = SemanticChoiceRegistry(())
    register_no_regen_scry_burn_and_aura_bounce_choices(reg)
    return reg


class NoRegenScryBurnAndAuraBounceTests(unittest.TestCase):
    def _cap_registry_with_fragment(self) -> CapabilityRegistry:
        base_doc = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        frag_path = (
            Path(__file__).resolve().parents[1]
            / "local"
            / "cap-fragments"
            / "no_regen_scry_burn_and_aura_bounce.json"
        )
        frag_doc = json.loads(frag_path.read_text(encoding="utf-8"))
        merged = {
            **base_doc,
            "capabilities": list(base_doc.get("capabilities", ())) + list(frag_doc["capabilities"]),
        }
        return CapabilityRegistry(merged)

    def test_rage_of_purphoros_wire_spec_and_compile(self) -> None:
        handlers = {fn: h for h in load_p2_wire_spec_handlers() for fn in h.face_names}
        self.assertIn(RAGE_OF_PURPHOROS_NAME, handlers)
        db = _resolve_pinned_db()
        rec = db.lookup(RAGE_OF_PURPHOROS_NAME)
        self.assertIsNotNone(rec)
        reg = self._cap_registry_with_fragment()
        ir = compile_oracle_card(rec, capability_registry=reg)
        self.assertEqual(len(ir.faces[0].nodes), 1)
        node = ir.faces[0].nodes[0]
        self.assertIn(RAGE_OF_PURPHOROS_CAPABILITY, node.capability_dependencies)
        self.assertEqual(node.effects[0]["op"], RAGE_OF_PURPHOROS_OP)

    def test_hubris_wire_spec_and_compile(self) -> None:
        handlers = {fn: h for h in load_p2_wire_spec_handlers() for fn in h.face_names}
        self.assertIn(HUBRIS_NAME, handlers)
        db = _resolve_pinned_db()
        rec = db.lookup(HUBRIS_NAME)
        self.assertIsNotNone(rec)
        reg = self._cap_registry_with_fragment()
        ir = compile_oracle_card(rec, capability_registry=reg)
        self.assertEqual(len(ir.faces[0].nodes), 1)
        node = ir.faces[0].nodes[0]
        self.assertIn(HUBRIS_CAPABILITY, node.capability_dependencies)
        self.assertEqual(node.effects[0]["op"], HUBRIS_OP)

    def test_rage_of_purphoros_resolves_deals_4_prohibits_regen_and_scries_1(self) -> None:
        state = _make_base_state()
        reg = _registry_with_handlers()
        handler = reg.handler_for_operation(RAGE_OF_PURPHOROS_OP)
        self.assertIsInstance(handler, RageOfPurphorosChoiceHandler)
        item = _FakeItem(ref="spell_rop", controller="p1")
        bound = bind_no_regen_scry_burn_and_aura_bounce_effect(item, {"op": RAGE_OF_PURPHOROS_OP})
        prep_target = handler.prepare(state, item, bound)
        self.assertIsInstance(prep_target.request.choice, ObjectChoice)
        self.assertNotIn("c_phased", prep_target.request.choice.legal_refs)

        comp_target = handler.complete(
            state,
            prep_target.request,
            prep_target.continuation_effect,
            {"target_ref": "c_bear"},
        )
        self.assertEqual(len(comp_target.prepend_effects), 1)

        prep_scry = handler.prepare(state, item, comp_target.prepend_effects[0])
        self.assertIsInstance(prep_scry.request.choice, ScalarChoice)
        comp_scry = handler.complete(
            state,
            prep_scry.request,
            prep_scry.continuation_effect,
            {"scry_put_bottom": "bottom"},
        )
        rec = execute_no_regen_scry_burn_and_aura_bounce_intent(state, comp_scry.intents[0])
        self.assertFalse(rec["fizzled"])
        self.assertEqual(rec["damage_dealt"], 4)
        self.assertEqual(state.cards["c_bear"].damage, 4)
        self.assertTrue(is_rage_of_purphoros_regen_prohibited(state, "c_bear", turn_sequence=3))
        self.assertFalse(is_rage_of_purphoros_regen_prohibited(state, "c_bear", turn_sequence=4))
        self.assertEqual(state.libraries["p1"], ["lib_second", "lib_top"])

    def test_rage_of_purphoros_prevented_and_redirected_still_prohibit_target_regen(self) -> None:
        # Prevented damage (all 4 prevented) still prohibits regeneration on target creature.
        state_prev = _make_base_state()
        rec_prev = execute_no_regen_scry_burn_and_aura_bounce_intent(
            state_prev,
            RageOfPurphorosIntent(
                controller="p1",
                source_ref="spell_rop",
                target_ref="c_bear",
                prevented_damage=4,
                scry_put_bottom=False,
                turn_sequence=3,
            ),
        )
        self.assertEqual(rec_prev["damage_dealt"], 0)
        self.assertEqual(state_prev.cards["c_bear"].damage, 0)
        self.assertTrue(is_rage_of_purphoros_regen_prohibited(state_prev, "c_bear", turn_sequence=3))
        self.assertEqual(rec_prev["scry_destination"], "top")
        self.assertEqual(state_prev.libraries["p1"], ["lib_top", "lib_second"])

        # Redirected damage to another creature still prohibits regeneration on ORIGINAL target only.
        state_redir = _make_base_state()
        rec_redir = execute_no_regen_scry_burn_and_aura_bounce_intent(
            state_redir,
            RageOfPurphorosIntent(
                controller="p1",
                source_ref="spell_rop",
                target_ref="c_bear",
                redirected_to_ref="c_other",
                redirected_to_kind="creature",
                scry_put_bottom=True,
                turn_sequence=3,
            ),
        )
        self.assertEqual(rec_redir["damage_dealt"], 4)
        self.assertEqual(state_redir.cards["c_bear"].damage, 0)
        self.assertEqual(state_redir.cards["c_other"].damage, 4)
        self.assertTrue(is_rage_of_purphoros_regen_prohibited(state_redir, "c_bear", turn_sequence=3))
        self.assertFalse(is_rage_of_purphoros_regen_prohibited(state_redir, "c_other", turn_sequence=3))

    def test_rage_of_purphoros_fizzle_skips_damage_regen_and_scry(self) -> None:
        state = _make_base_state()
        rec = execute_no_regen_scry_burn_and_aura_bounce_intent(
            state,
            RageOfPurphorosIntent(
                controller="p1",
                source_ref="spell_rop",
                target_ref="c_phased",
                scry_put_bottom=True,
                turn_sequence=3,
            ),
        )
        self.assertTrue(rec["fizzled"])
        self.assertEqual(rec["damage_dealt"], 0)
        self.assertFalse(rec["regeneration_prohibited"])
        self.assertEqual(rec["scry_destination"], "none")
        self.assertEqual(state.libraries["p1"], ["lib_top", "lib_second"])

    def test_rage_of_purphoros_rejects_illegal_target_and_invalid_scry(self) -> None:
        state = _make_base_state()
        handler = RageOfPurphorosChoiceHandler()
        item = _FakeItem(ref="spell_rop", controller="p1")
        prep = handler.prepare(state, item, {"op": RAGE_OF_PURPHOROS_OP, "controller": "p1", "source_ref": "spell_rop"})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(state, prep.request, prep.continuation_effect, {"target_ref": "c_phased"})

        prep_scry = handler.prepare(
            state,
            item,
            {"op": RAGE_OF_PURPHOROS_OP, "controller": "p1", "source_ref": "spell_rop", "target_ref": "c_bear"},
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(state, prep_scry.request, prep_scry.continuation_effect, {"scry_put_bottom": "middle"})

    def test_rage_of_purphoros_scry_log_hides_card_ref(self) -> None:
        state = _make_base_state()
        rec = execute_no_regen_scry_burn_and_aura_bounce_intent(
            state,
            RageOfPurphorosIntent(
                controller="p1",
                source_ref="spell_rop",
                target_ref="c_bear",
                scry_put_bottom=True,
                turn_sequence=3,
            ),
        )
        self.assertEqual(rec["scried_card_ref"], "lib_top")
        if state.events:
            self.assertNotIn("scried_card_ref", state.events[-1].details)
            self.assertNotIn("lib_top", state.events[-1].summary)

    def test_rage_of_purphoros_deterministic_replay(self) -> None:
        state_a = _make_base_state()
        state_b = _make_base_state()
        intent = RageOfPurphorosIntent(
            controller="p1",
            source_ref="spell_rop",
            target_ref="c_bear",
            scry_put_bottom=True,
            turn_sequence=3,
        )
        rec_a = execute_no_regen_scry_burn_and_aura_bounce_intent(state_a, intent)
        rec_b = execute_no_regen_scry_burn_and_aura_bounce_intent(state_b, intent)
        self.assertEqual(rec_a, rec_b)
        self.assertEqual(state_a.libraries["p1"], state_b.libraries["p1"])
        self.assertEqual(state_a.cards["c_bear"].damage, state_b.cards["c_bear"].damage)

    def test_hubris_returns_creature_and_auras_to_distinct_owners_skips_equipment(self) -> None:
        state = _make_base_state()
        self.assertEqual(attached_aura_refs(state, "c_bear"), ("a_buff", "a_curse"))
        rec = execute_no_regen_scry_burn_and_aura_bounce_intent(
            state,
            HubrisIntent(controller="p1", source_ref="spell_hubris", target_ref="c_bear", turn_sequence=3),
        )
        self.assertFalse(rec["fizzled"])
        self.assertEqual(state.hands["p2"], ["c_bear"])
        self.assertEqual(state.hands["p1"], ["a_buff"])
        self.assertEqual(state.hands["p3"], ["a_curse"])
        self.assertEqual(state.cards["c_bear"].zone, "hand")
        self.assertEqual(state.cards["a_buff"].zone, "hand")
        self.assertEqual(state.cards["a_curse"].zone, "hand")
        self.assertIsNone(state.cards["a_buff"].attached_to)
        # Non-Aura Equipment stays on battlefield!
        self.assertEqual(state.cards["eq_sword"].zone, "battlefield")

    def test_hubris_token_ceases_while_aura_returns(self) -> None:
        state = _make_base_state()
        rec = execute_no_regen_scry_burn_and_aura_bounce_intent(
            state,
            HubrisIntent(controller="p1", source_ref="spell_hubris", target_ref="c_token", turn_sequence=3),
        )
        self.assertFalse(rec["fizzled"])
        self.assertEqual(rec["tokens_ceased"], ["c_token"])
        self.assertEqual(state.cards["c_token"].zone, "ceased")
        self.assertNotIn("c_token", state.hands["p2"])
        self.assertIn("a_on_token", state.hands["p1"])
        self.assertEqual(state.cards["a_on_token"].zone, "hand")

    def test_hubris_fizzle_leaves_auras_attached(self) -> None:
        state = _make_base_state()
        self.assertFalse(is_legal_creature_target(state, "c_phased"))
        rec = execute_no_regen_scry_burn_and_aura_bounce_intent(
            state,
            HubrisIntent(controller="p1", source_ref="spell_hubris", target_ref="c_phased", turn_sequence=3),
        )
        self.assertTrue(rec["fizzled"])
        self.assertEqual(state.cards["a_buff"].attached_to, "c_bear")
        self.assertEqual(state.hands["p1"], [])
        self.assertEqual(state.hands["p2"], [])

    def test_hubris_rejects_illegal_target(self) -> None:
        state = _make_base_state()
        reg = _registry_with_handlers()
        handler = reg.handler_for_operation(HUBRIS_OP)
        self.assertIsInstance(handler, HubrisChoiceHandler)
        item = _FakeItem(ref="spell_hubris", controller="p1")
        prep = handler.prepare(state, item, {"op": HUBRIS_OP, "controller": "p1", "source_ref": "spell_hubris"})
        self.assertNotIn("a_buff", prep.request.choice.legal_refs)
        self.assertNotIn("c_phased", prep.request.choice.legal_refs)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(state, prep.request, prep.continuation_effect, {"target_ref": "a_buff"})

    def test_hubris_deterministic_replay(self) -> None:
        state_a = _make_base_state()
        state_b = _make_base_state()
        intent = HubrisIntent(controller="p1", source_ref="spell_hubris", target_ref="c_bear", turn_sequence=3)
        rec_a = execute_no_regen_scry_burn_and_aura_bounce_intent(state_a, intent)
        rec_b = execute_no_regen_scry_burn_and_aura_bounce_intent(state_b, intent)
        self.assertEqual(rec_a, rec_b)
        self.assertEqual(state_a.hands, state_b.hands)


if __name__ == "__main__":
    unittest.main()
