"""Strict unit and compiler tests for Fireflux Squad (C20 Ruthless Regiment)."""
from __future__ import annotations

import json
import os
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from tests.common import registry_without_capability, resolve_pinned_card_db
from quorune.carddb import CardDatabase
from quorune.characteristic_evaluation import type_parts
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.fireflux_squad import FirefluxSquadChoiceHandler
from quorune.semantic_choices.model import SemanticChoiceError, SemanticChoiceRequest
from quorune.semantic_runtime.fireflux_squad import (
    FIREFLUX_SQUAD_CAPABILITY,
    FIREFLUX_SQUAD_EVENT,
    FIREFLUX_SQUAD_HANDLER_ID,
    FIREFLUX_SQUAD_NAME,
    FIREFLUX_SQUAD_OP,
    FIREFLUX_SQUAD_STATS_KEY,
    FirefluxSquadAttackIntent,
    bind_fireflux_squad_effect,
    execute_fireflux_squad_attack_intent,
    execute_fireflux_squad_intent,
    legal_fireflux_targets,
)

FIREFLUX_SQUAD_ORACLE_ID = "d53fecd7-aa12-482e-8f45-5efe6348070d"

FRAGMENT_PATH = Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "fireflux_squad.json"


def _catalog_path() -> str:
    return os.environ.get("QUORUNE_CARD_CATALOG_PATH", str(resolve_pinned_card_db()))


def _registry_with_fragment() -> CapabilityRegistry:
    base = load_default_capability_registry()
    doc = base.to_dict() if hasattr(base, "to_dict") else json.loads(
        (Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json").read_text(encoding="utf-8")
    )
    for k in ("capability_count", "format", "shard_count", "shards"):
        doc.pop(k, None)
    if "capabilities" not in doc:
        doc["capabilities"] = list(base.capabilities())
    fragment = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    existing = {row["id"] for row in doc["capabilities"]}
    for raw_cap in fragment["capabilities"]:
        cap_id = raw_cap["id"]
        if cap_id not in existing:
            tests = tuple(raw_cap["tests"])
            doc["capabilities"].append(
                {
                    "id": cap_id,
                    "version": int(raw_cap["version"]),
                    "status": "trusted",
                    "official_rules": list(raw_cap["official_rules"]),
                    "supported_profiles": list(raw_cap["supported_profiles"]),
                    "dependencies": list(raw_cap["dependencies"]),
                    "implementation_components": list(raw_cap["implementation_components"]),
                    "positive_tests": [tests[2]] if len(tests) > 2 else list(tests[:1]),
                    "negative_tests": [tests[3]] if len(tests) > 3 else list(tests[:1]),
                    "interaction_tests": [tests[4]] if len(tests) > 4 else list(tests[:1]),
                    "multiplayer_tests": [tests[2]] if len(tests) > 2 else list(tests[:1]),
                    "privacy_tests": [tests[6]] if len(tests) > 6 else list(tests[:1]),
                    "replay_tests": [tests[5]] if len(tests) > 5 else list(tests[:1]),
                    "applicability": {
                        "summary": "Fireflux Squad optional attack trigger exiling another attacking creature to reveal and put a creature card tapped and attacking.",
                        "inputs": ["attacking_source", "other_controlled_attacking_creature_target", "controller_library"],
                        "outputs": ["exiled_target_or_ceased_token", "revealed_creature_tapped_and_attacking", "bottomed_remainder"],
                        "exclusions": ["self_exile", "non_attacking_target", "opponent_controlled_target"],
                    },
                    "required_evidence": [
                        "positive",
                        "negative",
                        "interaction",
                        "multiplayer",
                        "privacy",
                        "replay",
                    ],
                    "dependency_fail_closed_status": "passed",
                    "dependency_fail_closed_rationale": "Fails closed when capability is absent or untrusted.",
                    "implementation_mutation_status": "killed",
                    "implementation_mutation_rationale": "Fragment-only local verification.",
                    "blockers": [],
                }
            )
            existing.add(cap_id)
    reg = CapabilityRegistry(doc)
    ev_fp = base.evidence_fingerprint
    if ev_fp:
        reg.mark_evidence_verified(ev_fp)
    return reg


@dataclass
class _FakeCard:
    object_id: str
    ref: str
    name: str
    type_line: str
    zone: str = "battlefield"
    controller: str = "seat_a"
    owner: str = "seat_a"
    is_token: bool = False
    phased_out: bool = False
    tapped: bool = False
    is_attacking: bool = False
    attacking_player: str | None = None
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _FakePlayer:
    seat: str
    zones: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class _FakeState:
    cards: dict[str, _FakeCard] = field(default_factory=dict)
    players: dict[str, _FakePlayer] = field(default_factory=dict)
    combat_attackers: dict[str, str] = field(default_factory=dict)
    stats: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    turn_sequence: int = 3

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.events.append({"actor": actor, "code": code, "summary": summary, "details": dict(details)})

    def _effective_card_data(self, card: _FakeCard) -> dict[str, Any]:
        return {"name": card.name, "type_line": card.type_line}

    def _type_parts(self, type_line: str) -> Any:
        return type_parts(type_line)


def _add_card(state: _FakeState, card: _FakeCard) -> _FakeCard:
    state.cards[card.object_id] = card
    if card.zone in ("battlefield",):
        state.players[card.controller].zones.setdefault(card.zone, []).append(card.object_id)
    else:
        state.players[card.owner].zones.setdefault(card.zone, []).append(card.object_id)
    if card.is_attacking and card.attacking_player:
        state.combat_attackers[card.ref] = card.attacking_player
    return card


def _base_state() -> _FakeState:
    return _FakeState(
        players={
            "seat_a": _FakePlayer(seat="seat_a", zones={"battlefield": [], "library": [], "exile": []}),
            "seat_b": _FakePlayer(seat="seat_b", zones={"battlefield": [], "library": [], "exile": []}),
            "seat_c": _FakePlayer(seat="seat_c", zones={"battlefield": [], "library": [], "exile": []}),
        }
    )


class FirefluxSquadCompilerTests(unittest.TestCase):
    def test_fireflux_squad_exact_with_fragment_cap(self) -> None:
        db = CardDatabase(_catalog_path())
        card = db.lookup(FIREFLUX_SQUAD_NAME)
        self.assertIsNotNone(card)
        self.assertEqual(card.oracle_id, FIREFLUX_SQUAD_ORACLE_ID)

        compiled = compile_oracle_card(card, capability_registry=_registry_with_fragment())
        self.assertEqual(len(compiled.faces), 1)
        face = compiled.faces[0]
        self.assertEqual(len(face.nodes), 2)
        self.assertEqual(face.residuals, ())

        haste_node, attack_node = face.nodes
        self.assertTrue(haste_node.exact)
        self.assertEqual(haste_node.residual_ids, ())
        self.assertIn("combat.attack.haste", haste_node.capability_dependencies)
        self.assertIn("activation.tap_untap_cost.haste", haste_node.capability_dependencies)

        self.assertTrue(attack_node.exact)
        self.assertTrue(attack_node.lowerable)
        self.assertEqual(attack_node.residual_ids, ())
        self.assertEqual(attack_node.event, "creature.attacks")
        self.assertEqual(attack_node.event_condition, {"field": "card", "op": "eq", "value": "$source.ref"})
        self.assertEqual(attack_node.effects[0]["op"], FIREFLUX_SQUAD_OP)
        self.assertIn(FIREFLUX_SQUAD_CAPABILITY, attack_node.capability_dependencies)

    def test_fireflux_squad_fail_closed_without_cap(self) -> None:
        db = CardDatabase(_catalog_path())
        card = db.lookup(FIREFLUX_SQUAD_NAME)
        self.assertIsNotNone(card)

        omitted_compiled = compile_oracle_card(
            card, capability_registry=registry_without_capability(FIREFLUX_SQUAD_CAPABILITY),
        )
        omitted_face = omitted_compiled.faces[0]
        self.assertTrue(omitted_face.nodes[0].exact)
        self.assertFalse(omitted_face.nodes[1].exact)
        self.assertTrue(omitted_face.nodes[1].residual_ids)

        none_compiled = compile_oracle_card(card, capability_registry=None)
        none_face = none_compiled.faces[0]
        self.assertFalse(none_face.nodes[0].exact)
        self.assertFalse(none_face.nodes[1].exact)


class FirefluxSquadRuntimeTests(unittest.TestCase):
    def test_exile_other_attacker_reveals_creature_tapped_and_attacking_same_defender(self) -> None:
        state = _base_state()
        squad = _add_card(state, _FakeCard("o1", "c:squad", FIREFLUX_SQUAD_NAME, "Creature — Human Soldier", is_attacking=True, attacking_player="seat_b"))
        ally = _add_card(state, _FakeCard("o2", "c:ally", "Savannah Lions", "Creature — Cat", is_attacking=True, attacking_player="seat_c"))

        _add_card(state, _FakeCard("l1", "c:land1", "Mountain", "Basic Land — Mountain", zone="library"))
        _add_card(state, _FakeCard("l2", "c:spell1", "Lightning Bolt", "Instant", zone="library"))
        creature = _add_card(state, _FakeCard("l3", "c:drag", "Shivan Dragon", "Creature — Dragon", zone="library"))
        _add_card(state, _FakeCard("l4", "c:tail", "Plains", "Basic Land — Plains", zone="library"))

        self.assertEqual(legal_fireflux_targets(state, squad.ref, "seat_a"), (ally.ref,))

        intent = FirefluxSquadAttackIntent(
            controller="seat_a",
            source_ref=squad.ref,
            target_ref=ally.ref,
            accept_optional=True,
            stack_ref="stk:1",
        )
        details = execute_fireflux_squad_attack_intent(state, intent)

        # Target was exiled and removed from combat.
        self.assertEqual(ally.zone, "exile")
        self.assertIn(ally.object_id, state.players["seat_a"].zones["exile"])
        self.assertNotIn(ally.object_id, state.players["seat_a"].zones["battlefield"])
        self.assertNotIn(ally.ref, state.combat_attackers)
        self.assertFalse(ally.is_attacking)

        # Revealed up to and including first creature card.
        self.assertEqual(details["revealed_refs"], ["c:land1", "c:spell1", "c:drag"])
        self.assertEqual(details["put_onto_battlefield_ref"], "c:drag")
        self.assertTrue(details["tapped_and_attacking"])
        self.assertEqual(details["defending_player"], "seat_c")

        # Entered tapped and attacking the SAME defender (seat_c, not seat_b).
        self.assertEqual(creature.zone, "battlefield")
        self.assertEqual(creature.controller, "seat_a")
        self.assertTrue(creature.tapped)
        self.assertTrue(creature.is_attacking)
        self.assertEqual(creature.attacking_player, "seat_c")
        self.assertEqual(state.combat_attackers.get(creature.ref), "seat_c")
        self.assertIn(creature.object_id, state.players["seat_a"].zones["battlefield"])

        # Tail card remains on top, non-creature revealed cards moved to bottom.
        lib = state.players["seat_a"].zones["library"]
        self.assertEqual(lib[0], "l4")
        self.assertCountEqual(lib[1:], ["l1", "l2"])
        self.assertCountEqual(details["bottomed_refs"], ["c:land1", "c:spell1"])

        # Event & stats recorded.
        self.assertEqual(state.events[-1]["code"], FIREFLUX_SQUAD_EVENT)
        self.assertEqual(len(state.stats[FIREFLUX_SQUAD_STATS_KEY]), 1)

    def test_declining_optional_trigger_is_noop(self) -> None:
        state = _base_state()
        squad = _add_card(state, _FakeCard("o1", "c:squad", FIREFLUX_SQUAD_NAME, "Creature — Human Soldier", is_attacking=True, attacking_player="seat_b"))
        ally = _add_card(state, _FakeCard("o2", "c:ally", "Savannah Lions", "Creature — Cat", is_attacking=True, attacking_player="seat_b"))
        _add_card(state, _FakeCard("l1", "c:drag", "Shivan Dragon", "Creature — Dragon", zone="library"))

        details = execute_fireflux_squad_attack_intent(
            state,
            FirefluxSquadAttackIntent(controller="seat_a", source_ref=squad.ref, target_ref=ally.ref, accept_optional=False),
        )
        self.assertEqual(ally.zone, "battlefield")
        self.assertEqual(details["exiled_ref"], "")
        self.assertEqual(details["revealed_refs"], [])
        self.assertEqual(details["put_onto_battlefield_ref"], "")
        self.assertEqual(state.players["seat_a"].zones["library"], ["l1"])

    def test_token_target_exiles_and_ceases_to_exist(self) -> None:
        state = _base_state()
        squad = _add_card(state, _FakeCard("o1", "c:squad", FIREFLUX_SQUAD_NAME, "Creature — Human Soldier", is_attacking=True, attacking_player="seat_b"))
        token = _add_card(state, _FakeCard("t1", "c:tok", "Human Token", "Creature — Human", is_token=True, is_attacking=True, attacking_player="seat_b"))
        creature = _add_card(state, _FakeCard("l1", "c:drag", "Shivan Dragon", "Creature — Dragon", zone="library"))

        details = execute_fireflux_squad_attack_intent(
            state,
            FirefluxSquadAttackIntent(controller="seat_a", source_ref=squad.ref, target_ref=token.ref, accept_optional=True),
        )
        self.assertTrue(details["exiled_was_token"])
        self.assertEqual(token.zone, "ceased")
        self.assertNotIn(token.object_id, state.players["seat_a"].zones["exile"])
        self.assertEqual(creature.zone, "battlefield")
        self.assertTrue(creature.tapped)
        self.assertEqual(creature.attacking_player, "seat_b")

    def test_no_creature_in_library_bottoms_all_revealed(self) -> None:
        state = _base_state()
        squad = _add_card(state, _FakeCard("o1", "c:squad", FIREFLUX_SQUAD_NAME, "Creature — Human Soldier", is_attacking=True, attacking_player="seat_b"))
        ally = _add_card(state, _FakeCard("o2", "c:ally", "Savannah Lions", "Creature — Cat", is_attacking=True, attacking_player="seat_b"))
        _add_card(state, _FakeCard("l1", "c:m1", "Mountain", "Basic Land — Mountain", zone="library"))
        _add_card(state, _FakeCard("l2", "c:m2", "Lightning Bolt", "Instant", zone="library"))

        details = execute_fireflux_squad_attack_intent(
            state,
            FirefluxSquadAttackIntent(controller="seat_a", source_ref=squad.ref, target_ref=ally.ref, accept_optional=True),
        )
        self.assertEqual(ally.zone, "exile")
        self.assertEqual(details["put_onto_battlefield_ref"], "")
        self.assertFalse(details["tapped_and_attacking"])
        self.assertCountEqual(details["revealed_refs"], ["c:m1", "c:m2"])
        self.assertCountEqual(details["bottomed_refs"], ["c:m1", "c:m2"])
        self.assertCountEqual(state.players["seat_a"].zones["library"], ["l1", "l2"])

    def test_illegal_or_self_target_skipped_on_resolution(self) -> None:
        state = _base_state()
        squad = _add_card(state, _FakeCard("o1", "c:squad", FIREFLUX_SQUAD_NAME, "Creature — Human Soldier", is_attacking=True, attacking_player="seat_b"))
        non_attacker = _add_card(state, _FakeCard("o2", "c:idle", "Bear", "Creature — Bear", is_attacking=False))
        _add_card(state, _FakeCard("l1", "c:drag", "Shivan Dragon", "Creature — Dragon", zone="library"))

        for bad_target in (squad.ref, non_attacker.ref, "c:missing"):
            details = execute_fireflux_squad_attack_intent(
                state,
                FirefluxSquadAttackIntent(controller="seat_a", source_ref=squad.ref, target_ref=bad_target, accept_optional=True),
            )
            self.assertEqual(details["skipped_reason"], "illegal_or_missing_target")
            self.assertEqual(details["revealed_refs"], [])
            self.assertEqual(state.players["seat_a"].zones["library"], ["l1"])

    def test_choice_handler_validation_and_roundtrip(self) -> None:
        state = _base_state()
        squad = _add_card(state, _FakeCard("o1", "c:squad", FIREFLUX_SQUAD_NAME, "Creature — Human Soldier", is_attacking=True, attacking_player="seat_b"))
        ally = _add_card(state, _FakeCard("o2", "c:ally", "Savannah Lions", "Creature — Cat", is_attacking=True, attacking_player="seat_b"))
        opp = _add_card(state, _FakeCard("o3", "c:opp", "Goblin", "Creature — Goblin", controller="seat_b", owner="seat_b", is_attacking=True, attacking_player="seat_a"))
        _add_card(state, _FakeCard("l1", "c:drag", "Shivan Dragon", "Creature — Dragon", zone="library"))

        # Registered in defaults.
        reg = default_semantic_choice_registry()
        self.assertIsInstance(reg.handler_for_operation(FIREFLUX_SQUAD_OP), FirefluxSquadChoiceHandler)

        handler = FirefluxSquadChoiceHandler()
        item = SimpleNamespace(controller="seat_a", source_ref=squad.ref, ref="stk:1")
        bound = bind_fireflux_squad_effect(state, item, {"op": FIREFLUX_SQUAD_OP, "player": "$controller", "source": "$source"})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["legal_target_refs"], [ally.ref])

        prep = handler.prepare(state, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, (ally.ref,))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(state, item, prep.continuation_effect, squad.ref)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(state, item, prep.continuation_effect, opp.ref)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(state, item, prep.continuation_effect, [ally.ref, opp.ref])

        # Declining succeeds.
        decline = handler.complete(state, item, prep.continuation_effect, {"accept": False})
        self.assertFalse(decline.intents[0].accept_optional)

        # Accepting executes cleanly via dispatch helper.
        accept = handler.complete(state, item, prep.continuation_effect, {"target_ref": [ally.ref]})
        actor, details = execute_fireflux_squad_intent(state, accept.intents[0])
        self.assertEqual(actor, "seat_a")
        self.assertEqual(details["put_onto_battlefield_ref"], "c:drag")


if __name__ == "__main__":
    unittest.main()
