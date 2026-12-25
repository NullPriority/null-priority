"""Tests for Rakshasa Debaser attack-triggered reanimation from defending
player's graveyard, Encore sibling exactness, target revalidation, and
multiplayer defender handling.
"""
from __future__ import annotations

from fixture_event_log import append_mapping_fixture_event
import json
import unittest
from pathlib import Path
from typing import Any
from stack_item_support import make_stack_item as _build_stack_item

try:
    from tests.common import resolve_pinned_card_db
except ModuleNotFoundError:
    from common import resolve_pinned_card_db
from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices.attack_defender_graveyard_reanimate import (
    AttackDefenderGraveyardReanimateChoiceHandler,
    register_attack_defender_graveyard_reanimate_choices,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.attack_defender_graveyard_reanimate import (
    ATTACK_DEFENDER_GY_REANIMATE_CAPABILITY,
    ATTACK_DEFENDER_GY_REANIMATE_EVENT,
    ATTACK_DEFENDER_GY_REANIMATE_HANDLER_ID,
    ATTACK_DEFENDER_GY_REANIMATE_OP,
    ATTACK_DEFENDER_GY_REANIMATE_STATS_KEY,
    ATTACK_DEFENDER_GY_REANIMATE_TEMPLATE_ID,
    RAKSHASA_DEBASER_NAME,
    AttackDefenderGraveyardReanimateIntent,
    bind_attack_defender_graveyard_reanimate_effect,
    execute_attack_defender_graveyard_reanimate_intent,
    is_legal_defender_graveyard_creature_target,
    legal_defender_graveyard_creature_targets,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from native_database_fixture import native_database_teardown

RAKSHASA_DEBASER_ORACLE_ID = "db286eef-f0df-4f7c-8e06-957447166950"

_REPO_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_REGISTRY_PATH = _REPO_ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _REPO_ROOT / "tests" / "fixtures" / "cap-fragments" / "rakshasa_debaser.json"
_WIRE_SPEC_PATH = (
    _REPO_ROOT
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "attack_defender_graveyard_reanimate.json"
)
_PINNED_DB = resolve_pinned_card_db()


def _registry_with_fragment_cap() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for cap in fragment["capabilities"]:
        cap_id = cap["id"]
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": cap["version"],
                "status": "trusted",
                "official_rules": list(cap["official_rules"]),
                "supported_profiles": list(cap["supported_profiles"]),
                "dependencies": list(cap["dependencies"]),
                "implementation_components": list(cap["implementation_components"]),
                "applicability": {
                    "summary": "Attack trigger reanimating target creature card from defending player's graveyard.",
                    "inputs": ["oracle text matching Rakshasa Debaser attack trigger"],
                    "outputs": ["exact lowerable OracleNode gated on capability closure"],
                    "exclusions": ["non-matching oracle text or untrusted capability"],
                },
                "required_evidence": [
                    "positive",
                    "negative",
                    "interaction",
                    "multiplayer",
                    "privacy",
                    "replay",
                ],
                "positive_tests": list(cap["tests"]),
                "negative_tests": ["test_compile_fail_closed_without_cap"],
                "interaction_tests": ["test_compile_exact_with_fragment_cap_and_encore_sibling"],
                "multiplayer_tests": ["test_multiplayer_defending_player_and_planeswalker_controller"],
                "privacy_tests": ["test_reanimate_defender_graveyard_creature_under_controller"],
                "replay_tests": ["test_reanimate_defender_graveyard_creature_under_controller"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in attack_defender_graveyard_reanimate.json.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without fragment capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(
        load_default_capability_registry()._evidence_fingerprint
    )
    return registry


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
        append_mapping_fixture_event(self, actor, code, summary, details)


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2", "p3"),
    *,
    turn_number: int = 3,
) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True, life=40)
        for seat in seats
    }
    state = GameState(
        game_id="test-rakshasa-debaser",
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
    zone: str = "graveyard",
    type_line: str = "Creature — Zombie",
    oracle_id: str = "",
    is_token: bool = False,
    tapped: bool = False,
    zone_change_counter: int = 1,
    keywords: tuple[str, ...] = (),
) -> CardInstance:
    ann: dict[str, Any] = {
        "name": name,
        "type_line": type_line,
        "keywords": list(keywords),
    }
    card = CardInstance(
        object_id=f"obj-{ref}",
        ref=ref,
        oracle_id=oracle_id or f"oracle-{ref}",
        printed_name=name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
        is_token=is_token,
        tapped=tapped,
        zone_change_counter=zone_change_counter,
        annotations=ann,
    )
    state.cards[ref] = card
    if zone in ("battlefield", "graveyard", "hand", "exile", "library"):
        bucket = getattr(state.players[owner], zone, None)
        if isinstance(bucket, list) and ref not in bucket:
            bucket.append(ref)
    return card


def _make_stack_item(
    ref: str = "stk-1",
    *,
    controller: str = "p1",
    context: dict[str, Any] | None = None,
    targets: tuple[str, ...] = (),
) -> StackItem:
    return _build_stack_item(
        stack_id=f"stack-{ref}", ref=ref, kind="triggered_ability",
        controller=controller, label=f"{RAKSHASA_DEBASER_NAME} attack trigger",
        card_object_id="rakshasa-1", source_object_id="rakshasa-1",
        targets=targets, context=dict(context or {}), mana_spent_counts=None,
    )


class AttackDefenderGraveyardReanimateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_wire_spec_and_fragment_metadata(self) -> None:
        spec = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 1)
        handler = spec["handlers"][0]
        self.assertEqual(handler["card_name"], RAKSHASA_DEBASER_NAME)
        self.assertEqual(handler["expected_node_count"], 2)
        self.assertTrue(handler["require_siblings_exact"])
        self.assertTrue(handler["require_all_specs_matched"])

        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["cards"][0]["oracle_id"], RAKSHASA_DEBASER_ORACLE_ID)
        self.assertEqual(
            fragment["capabilities"][0]["id"],
            ATTACK_DEFENDER_GY_REANIMATE_CAPABILITY,
        )

    def test_compile_exact_with_fragment_cap_and_encore_sibling(self) -> None:
        card = self.db.lookup(RAKSHASA_DEBASER_NAME)
        self.assertEqual(card.oracle_id, RAKSHASA_DEBASER_ORACLE_ID)
        reg = _registry_with_fragment_cap()
        compiled = compile_oracle_card(card, capability_registry=reg)
        self.assertEqual(compiled.status, "exact")
        self.assertEqual(len(compiled.faces), 1)
        face = compiled.faces[0]
        self.assertTrue(face.exact)
        self.assertEqual(len(face.nodes), 2)

        attack_node, encore_node = face.nodes
        self.assertEqual(attack_node.kind, "triggered_ability")
        self.assertEqual(attack_node.active_zone, "battlefield")
        self.assertEqual(attack_node.event, "creature.attacks")
        self.assertEqual(
            attack_node.event_condition,
            {"field": "card", "op": "eq", "value": "$source.ref"},
        )
        self.assertEqual(attack_node.template_id, ATTACK_DEFENDER_GY_REANIMATE_TEMPLATE_ID)
        self.assertTrue(attack_node.lowerable)
        self.assertTrue(attack_node.exact)
        self.assertEqual(
            attack_node.effects[0]["op"],
            ATTACK_DEFENDER_GY_REANIMATE_OP,
        )
        self.assertEqual(
            attack_node.capability_dependencies,
            (ATTACK_DEFENDER_GY_REANIMATE_CAPABILITY,),
        )

        # Encore sibling must remain exact and untouched.
        self.assertEqual(encore_node.kind, "activated_ability")
        self.assertEqual(encore_node.template_id, "fixed-encore-activation-v1")
        self.assertTrue(encore_node.lowerable)
        self.assertTrue(encore_node.exact)
        self.assertEqual(
            encore_node.handlers[0]["handler_id"],
            "ability.activated.encore.v1",
        )

    def test_compile_fail_closed_without_cap(self) -> None:
        card = self.db.lookup(RAKSHASA_DEBASER_NAME)
        from tests.common import registry_without_capability

        default_reg = registry_without_capability(ATTACK_DEFENDER_GY_REANIMATE_CAPABILITY)
        compiled = compile_oracle_card(card, capability_registry=default_reg)
        self.assertEqual(compiled.status, "partial")
        face = compiled.faces[0]
        self.assertFalse(face.exact)
        attack_node, encore_node = face.nodes
        self.assertFalse(attack_node.exact)
        self.assertTrue(attack_node.residual_ids)
        self.assertTrue(encore_node.exact)
        self.assertEqual(encore_node.template_id, "fixed-encore-activation-v1")

    def test_default_registry_registration(self) -> None:
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(ATTACK_DEFENDER_GY_REANIMATE_OP)
        self.assertEqual(handler.handler_id, ATTACK_DEFENDER_GY_REANIMATE_HANDLER_ID)

        local = SemanticChoiceRegistry()
        register_attack_defender_graveyard_reanimate_choices(local)
        self.assertEqual(
            local.handler_for_operation(ATTACK_DEFENDER_GY_REANIMATE_OP).handler_id,
            ATTACK_DEFENDER_GY_REANIMATE_HANDLER_ID,
        )

    def test_reanimate_defender_graveyard_creature_under_controller(self) -> None:
        state = _make_state(seats=("p1", "p2"))
        _add_card(
            state,
            "rakshasa-1",
            RAKSHASA_DEBASER_NAME,
            owner="p1",
            zone="battlefield",
            type_line="Creature — Demon",
        )
        # Legal target (with haste — Ruling 2020-11-10: still can't attack this combat).
        target = _add_card(
            state,
            "p2-gy-haste",
            "Bloodghast Rider",
            owner="p2",
            zone="graveyard",
            type_line="Creature — Vampire",
            zone_change_counter=2,
            keywords=("Haste",),
        )
        # Illegal targets: noncreature, token, own graveyard creature.
        _add_card(
            state,
            "p2-gy-sorcery",
            "Sign in Blood",
            owner="p2",
            zone="graveyard",
            type_line="Sorcery",
        )
        _add_card(
            state,
            "p2-gy-token",
            "Zombie Token",
            owner="p2",
            zone="graveyard",
            type_line="Token Creature — Zombie",
            is_token=True,
        )
        _add_card(
            state,
            "p1-gy-creature",
            "Own Demon",
            owner="p1",
            zone="graveyard",
            type_line="Creature — Demon",
        )
        host = _FakeHost(state)
        hash_before = authoritative_state_hash(state)

        # Verify legal target filter.
        legal = legal_defender_graveyard_creature_targets(
            host, controller="p1", defending_player="p2"
        )
        self.assertEqual(legal, ("p2-gy-haste",))

        handler = AttackDefenderGraveyardReanimateChoiceHandler()
        item = _make_stack_item(controller="p1")
        bound = bind_attack_defender_graveyard_reanimate_effect(
            host,
            item,
            {"op": ATTACK_DEFENDER_GY_REANIMATE_OP, "player": "$controller"},
        )
        assert bound is not None
        prep = handler.prepare(host, item, bound)
        # 2-player game auto-binds sole opponent p2 and prompts target choice.
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("p2-gy-haste",))

        comp = handler.complete(
            host,
            prep.request,
            prep.continuation_effect,
            {"target_card_ref": "p2-gy-haste"},
        )
        self.assertEqual(len(comp.intents), 1)
        intent = comp.intents[0]
        self.assertIsInstance(intent, AttackDefenderGraveyardReanimateIntent)
        self.assertEqual(intent.target_zone_change_counter, 2)

        record = execute_creation_intent(host, intent)
        self.assertTrue(record["resolved"])
        self.assertTrue(record["reanimated"])
        self.assertFalse(record["enters_attacking"])
        self.assertFalse(record["can_attack_this_combat"])
        self.assertEqual(record["owner"], "p2")
        self.assertEqual(record["controller"], "p1")

        self.assertEqual(target.zone, "battlefield")
        self.assertEqual(target.controller, "p1")
        self.assertEqual(target.owner, "p2")
        self.assertFalse(target.tapped)
        self.assertEqual(target.zone_change_counter, 3)
        self.assertNotEqual(authoritative_state_hash(state), hash_before)
        self.assertEqual(host.events[-1]["code"], ATTACK_DEFENDER_GY_REANIMATE_EVENT)
        self.assertEqual(len(host.stats[ATTACK_DEFENDER_GY_REANIMATE_STATS_KEY]), 1)

    def test_multiplayer_defending_player_and_planeswalker_controller(self) -> None:
        state = _make_state(seats=("p1", "p2", "p3"))
        _add_card(state, "p2-gy-cre", "Seat2 Creature", owner="p2", zone="graveyard")
        _add_card(state, "p3-gy-cre", "Seat3 Creature", owner="p3", zone="graveyard")
        host = _FakeHost(state)
        handler = AttackDefenderGraveyardReanimateChoiceHandler()
        item = _make_stack_item(controller="p1")

        prep1 = handler.prepare(
            host,
            item,
            {"op": ATTACK_DEFENDER_GY_REANIMATE_OP, "controller": "p1", "source_ref": "rakshasa-1"},
        )
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.legal_values, ("p2", "p3"))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host,
                prep1.request,
                prep1.continuation_effect,
                {"defending_player": "p1"},
            )

        comp1 = handler.complete(
            host,
            prep1.request,
            prep1.continuation_effect,
            {"defending_player": "p3"},
        )
        self.assertEqual(len(comp1.prepend_effects), 1)
        prep2 = handler.prepare(host, item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.legal_refs, ("p3-gy-cre",))

        # Planeswalker controller fallback (Ruling 2020-11-10).
        pw_item = _make_stack_item(
            controller="p1",
            context={"attacked_planeswalker_controller": "p3"},
        )
        bound = bind_attack_defender_graveyard_reanimate_effect(
            host,
            pw_item,
            {"op": ATTACK_DEFENDER_GY_REANIMATE_OP},
        )
        assert bound is not None
        self.assertEqual(bound["defending_player"], "p3")

    def test_target_revalidation_rejects_zone_change_or_illegal_target(self) -> None:
        state = _make_state(seats=("p1", "p2"))
        card = _add_card(
            state,
            "p2-gy-cre",
            "Reanimatable",
            owner="p2",
            zone="graveyard",
            zone_change_counter=4,
        )
        host = _FakeHost(state)

        # Simulate CR 400.7: card left graveyard and came back (zcc incremented).
        card.zone_change_counter = 6
        self.assertFalse(
            is_legal_defender_graveyard_creature_target(
                host,
                controller="p1",
                defending_player="p2",
                target_ref="p2-gy-cre",
                expected_zone_change_counter=4,
            )
        )
        intent = AttackDefenderGraveyardReanimateIntent(
            controller="p1",
            source_ref="rakshasa-1",
            defending_player="p2",
            target_card_ref="p2-gy-cre",
            target_zone_change_counter=4,
            had_target=True,
            target_illegal=False,
        )
        record = execute_attack_defender_graveyard_reanimate_intent(host, intent)
        self.assertFalse(record["resolved"])
        self.assertFalse(record["reanimated"])
        self.assertEqual(record["reason"], "target_no_longer_legal")
        self.assertEqual(card.zone, "graveyard")

        # Empty graveyard -> auto-continue fizzle.
        card.zone = "exile"
        handler = AttackDefenderGraveyardReanimateChoiceHandler()
        item = _make_stack_item(controller="p1")
        prep = handler.prepare(
            host,
            item,
            {
                "op": ATTACK_DEFENDER_GY_REANIMATE_OP,
                "controller": "p1",
                "source_ref": "rakshasa-1",
                "defending_player": "p2",
            },
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        fizzle = execute_attack_defender_graveyard_reanimate_intent(
            host, prep.preparation_intents[0]
        )
        self.assertFalse(fizzle["resolved"])
        self.assertFalse(fizzle["reanimated"])


if __name__ == "__main__":
    unittest.main()
