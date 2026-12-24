"""Tests for Invigorate (CMD Mirror Mastery)."""

from __future__ import annotations

import json
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry
from quorune.semantic_choices.invigorate_alt_cost import (
    INVIGORATE_CHOICE_HANDLERS,
    InvigorateAltCostOpponentChoiceHandler,
    InvigorateTargetCreatureChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.invigorate_alt_cost import (
    INVIGORATE_ALT_COST_CAPABILITY,
    INVIGORATE_ALT_COST_OP,
    INVIGORATE_INTENT_TYPES,
    INVIGORATE_MANA_VALUE,
    INVIGORATE_OPS,
    INVIGORATE_PUMP_CAPABILITY,
    INVIGORATE_PUMP_OP,
    INVIGORATE_STATS_KEY,
    InvigorateAltCostIntent,
    InvigoratePumpIntent,
    bind_invigorate_effect,
    compute_invigorate_total_cost,
    controls_forest,
    execute_invigorate_intent,
    legal_invigorate_alt_cost_opponents,
    legal_invigorate_creature_targets,
)
from tests.common import registry_without_capability, resolve_pinned_card_db

INVIGORATE_ORACLE_ID = "9264c198-76c7-4ac0-9334-37c691de1b54"

ROOT = Path(__file__).resolve().parents[1]
FRAGMENT_PATH = ROOT / "tests" / "fixtures" / "cap-fragments" / "invigorate.json"


@dataclass
class _StubPlayer:
    seat: str
    life: int = 40
    in_game: bool = True
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubCard:
    ref: str
    name: str
    type_line: str
    controller: str
    owner: str = ""
    zone: str = "battlefield"
    keywords: tuple[str, ...] = ()
    annotations: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.owner:
            self.owner = self.controller


@dataclass
class _StubState:
    players: dict[str, _StubPlayer]
    cards: dict[str, _StubCard]
    stats: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)


class _StubHost:
    def __init__(self, state: _StubState) -> None:
        self.state = state


def _make_state(*, include_forest: bool = True) -> _StubState:
    cards: dict[str, _StubCard] = {
        "bear": _StubCard(
            ref="bear",
            name="Grizzly Bears",
            type_line="Creature — Bear",
            controller="p1",
        ),
        "opp_elf": _StubCard(
            ref="opp_elf",
            name="Llanowar Elves",
            type_line="Creature — Elf Druid",
            controller="p2",
        ),
    }
    if include_forest:
        cards["forest"] = _StubCard(
            ref="forest",
            name="Forest",
            type_line="Basic Land — Forest",
            controller="p1",
        )
    return _StubState(
        players={
            "p1": _StubPlayer(seat="p1", life=40),
            "p2": _StubPlayer(seat="p2", life=40),
            "p3": _StubPlayer(seat="p3", life=40),
        },
        cards=cards,
    )


def _registry_with_fragment() -> CapabilityRegistry:
    from quorune.rules.capabilities import read_capability_registry_document

    doc = read_capability_registry_document(
        ROOT / "quorune" / "rules" / "capability-registry.json"
    )
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    fragment_ids = {cap["id"] for cap in frag["capabilities"]}
    doc["capabilities"] = [row for row in doc["capabilities"] if row["id"] not in fragment_ids]
    for cap in frag["capabilities"]:
        doc["capabilities"].append(
            {
                "id": cap["id"],
                "version": cap["version"],
                "status": "trusted",
                "official_rules": list(cap["official_rules"]),
                "supported_profiles": list(cap["supported_profiles"]),
                "dependencies": list(cap["dependencies"]),
                "implementation_components": list(cap["implementation_components"]),
                "positive_tests": list(cap["tests"]),
                "negative_tests": list(cap["tests"]),
                "interaction_tests": list(cap["tests"]),
                "multiplayer_tests": list(cap["tests"]),
                "privacy_tests": list(cap["tests"]),
                "replay_tests": list(cap["tests"]),
                "required_evidence": ["positive", "negative", "replay"],
                "blockers": list(cap["blockers"]),
                "applicability": {
                    "summary": f"Invigorate fragment capability {cap['id']}.",
                    "inputs": ["controller, source_ref, target/opponent selection"],
                    "outputs": ["Invigorate alternative cost payment or +4/+4 EOT pump"],
                    "exclusions": ["non-Invigorate cards"],
                },
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Invigorate unit test fragment verification.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Invigorate runtime implementation mutates only explicit targets/players.",
            }
        )
    return CapabilityRegistry(doc)


class InvigorateWireAndFragmentTests(unittest.TestCase):
    def test_wire_spec_loads_and_matches_ops(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        face_names = {name for h in handlers for name in h.face_names}
        self.assertIn("Invigorate", face_names)
        self.assertIn(INVIGORATE_ALT_COST_OP, INVIGORATE_OPS)
        self.assertIn(INVIGORATE_PUMP_OP, INVIGORATE_OPS)
        self.assertEqual(len(INVIGORATE_INTENT_TYPES), 2)

    def test_cap_fragment_schema_and_exactness_under_fragment(self) -> None:
        self.assertTrue(FRAGMENT_PATH.exists(), f"Missing fragment: {FRAGMENT_PATH}")
        frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["cards"][0]["name"], "Invigorate")
        self.assertEqual(frag["cards"][0]["oracle_id"], INVIGORATE_ORACLE_ID)
        cap_ids = {c["id"] for c in frag["capabilities"]}
        self.assertEqual(
            cap_ids,
            {INVIGORATE_ALT_COST_CAPABILITY, INVIGORATE_PUMP_CAPABILITY},
        )

        db = CardDatabase(resolve_pinned_card_db())
        card = db.lookup("Invigorate")
        self.assertIsNotNone(card)

        # Without fragment capabilities trusted: fail-closed (not exact).
        empty_ir = compile_oracle_card(
            card,
            capability_registry=registry_without_capability(
                INVIGORATE_ALT_COST_CAPABILITY, INVIGORATE_PUMP_CAPABILITY,
            ),
        )
        self.assertNotEqual(empty_ir.status, "exact")
        self.assertGreater(len(empty_ir.material_residuals), 0)

        # Under fragment cap: both nodes rewrite via invigorate_alt_cost.json with
        # exact templates, effects, target_schema, and capability closures; the only
        # blocker prior to central evidence-shard merge is evidence_index:unverified.
        ir = compile_oracle_card(card, capability_registry=_registry_with_fragment())
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 2)
        self.assertEqual(face.nodes[0].template_id, "invigorate-alt-cost-opponent-life-gain-v1")
        self.assertEqual(face.nodes[0].effects[0]["op"], INVIGORATE_ALT_COST_OP)
        self.assertEqual(
            face.nodes[0].capability_dependencies,
            (INVIGORATE_ALT_COST_CAPABILITY,),
        )
        self.assertEqual(
            face.nodes[0].capability_closure,
            (INVIGORATE_ALT_COST_CAPABILITY,),
        )
        self.assertEqual(face.nodes[1].template_id, "invigorate-pump-plus4-plus4-eot-v1")
        self.assertEqual(face.nodes[1].effects[0]["op"], INVIGORATE_PUMP_OP)
        self.assertEqual(
            face.nodes[1].capability_dependencies,
            (INVIGORATE_PUMP_CAPABILITY,),
        )
        self.assertEqual(
            face.nodes[1].capability_closure,
            (INVIGORATE_PUMP_CAPABILITY,),
        )
        for residual in ir.material_residuals:
            self.assertEqual(residual.blockers, ("capability:evidence_index:unverified",))

    def test_invigorate_choice_handlers_register_cleanly(self) -> None:
        registry = SemanticChoiceRegistry()
        for handler in INVIGORATE_CHOICE_HANDLERS:
            registry.register(handler)
        self.assertEqual(len(INVIGORATE_CHOICE_HANDLERS), 2)


class InvigorateRuntimeTests(unittest.TestCase):
    def test_alt_cost_requires_forest_and_legal_opponent(self) -> None:
        no_forest_state = _make_state(include_forest=False)
        no_forest_host = _StubHost(no_forest_state)
        self.assertFalse(controls_forest(no_forest_host, "p1"))
        with self.assertRaises(SemanticNodeError):
            execute_invigorate_intent(
                no_forest_host,
                InvigorateAltCostIntent(
                    controller="p1",
                    source_ref="invig_1",
                    use_alternative_cost=True,
                    opponent_seat="p2",
                ),
            )

        state = _make_state(include_forest=True)
        host = _StubHost(state)
        self.assertTrue(controls_forest(host, "p1"))

        # Self is not an opponent.
        with self.assertRaises(SemanticNodeError):
            execute_invigorate_intent(
                host,
                InvigorateAltCostIntent(
                    controller="p1",
                    source_ref="invig_1",
                    use_alternative_cost=True,
                    opponent_seat="p1",
                ),
            )

        # Out-of-game opponent is illegal.
        state.players["p3"].in_game = False
        self.assertEqual(legal_invigorate_alt_cost_opponents(host, "p1"), ("p2",))
        with self.assertRaises(SemanticNodeError):
            execute_invigorate_intent(
                host,
                InvigorateAltCostIntent(
                    controller="p1",
                    source_ref="invig_1",
                    use_alternative_cost=True,
                    opponent_seat="p3",
                ),
            )

        # Legal alternative cost causes chosen opponent to gain 3 life.
        res = execute_invigorate_intent(
            host,
            InvigorateAltCostIntent(
                controller="p1",
                source_ref="invig_1",
                use_alternative_cost=True,
                opponent_seat="p2",
            ),
        )
        self.assertTrue(res["paid"])
        self.assertEqual(res["life_gained"], 3)
        self.assertEqual(state.players["p2"].life, 43)
        self.assertEqual(res["mana_value"], INVIGORATE_MANA_VALUE)

    def test_alt_cost_blocks_cant_gain_life_but_allows_replacement(self) -> None:
        state = _make_state(include_forest=True)
        host = _StubHost(state)
        # p2 cannot gain life; p3 has Sulfuric Vortex-style replacement.
        state.players["p2"].annotations["cant_gain_life"] = True
        state.players["p3"].annotations["life_gain_replaced_with_nothing"] = True

        self.assertEqual(legal_invigorate_alt_cost_opponents(host, "p1"), ("p3",))

        with self.assertRaises(SemanticNodeError):
            execute_invigorate_intent(
                host,
                InvigorateAltCostIntent(
                    controller="p1",
                    source_ref="invig_1",
                    use_alternative_cost=True,
                    opponent_seat="p2",
                ),
            )

        res = execute_invigorate_intent(
            host,
            InvigorateAltCostIntent(
                controller="p1",
                source_ref="invig_1",
                use_alternative_cost=True,
                opponent_seat="p3",
            ),
        )
        self.assertTrue(res["paid"])
        self.assertTrue(res["life_gain_replaced"])
        self.assertEqual(res["life_gained"], 0)
        self.assertEqual(state.players["p3"].life, 40)

    def test_total_cost_keeps_mana_value_three(self) -> None:
        alt = compute_invigorate_total_cost(
            use_alternative_cost=True,
            cost_increases=2,
            cost_reductions=1,
        )
        self.assertEqual(alt["generic_mana"], 1)
        self.assertEqual(alt["green_mana"], 0)
        self.assertEqual(alt["opponent_life_gain"], 3)
        self.assertEqual(alt["mana_value"], 3)

        normal = compute_invigorate_total_cost(
            use_alternative_cost=False,
            cost_increases=1,
            cost_reductions=2,
        )
        self.assertEqual(normal["generic_mana"], 1)
        self.assertEqual(normal["green_mana"], 1)
        self.assertEqual(normal["opponent_life_gain"], 0)
        self.assertEqual(normal["mana_value"], 3)

    def test_pump_applies_plus4_eot_and_revalidates_target(self) -> None:
        state = _make_state(include_forest=True)
        host = _StubHost(state)

        res = execute_invigorate_intent(
            host,
            InvigoratePumpIntent(
                controller="p1",
                source_ref="invig_1",
                target_ref="bear",
            ),
        )
        self.assertTrue(res["resolved"])
        self.assertFalse(res["fizzled"])
        self.assertEqual(state.cards["bear"].annotations["power_bonus"], 4)
        self.assertEqual(state.cards["bear"].annotations["toughness_bonus"], 4)
        self.assertEqual(
            state.cards["bear"].annotations["eot_stat_modifiers"][0]["duration"],
            "until_end_of_turn",
        )

        # Target gains hexproof before resolution (opponent's creature) -> fizzles.
        state.cards["opp_elf"].annotations["hexproof"] = True
        fizzled_hex = execute_invigorate_intent(
            host,
            InvigoratePumpIntent(
                controller="p1",
                source_ref="invig_2",
                target_ref="opp_elf",
            ),
        )
        self.assertFalse(fizzled_hex["resolved"])
        self.assertTrue(fizzled_hex["fizzled"])
        self.assertEqual(fizzled_hex["reason"], "protected_creature_target")

        # Target leaves battlefield before resolution -> fizzles.
        state.cards["bear"].zone = "graveyard"
        fizzled_gone = execute_invigorate_intent(
            host,
            InvigoratePumpIntent(
                controller="p1",
                source_ref="invig_3",
                target_ref="bear",
            ),
        )
        self.assertFalse(fizzled_gone["resolved"])
        self.assertTrue(fizzled_gone["fizzled"])
        self.assertEqual(fizzled_gone["reason"], "illegal_creature_target")

    def test_choice_handlers_and_binder(self) -> None:
        state = _make_state(include_forest=True)
        host = _StubHost(state)
        state.players["p2"].annotations["cant_gain_life"] = True
        state.cards["opp_elf"].annotations["hexproof"] = True

        alt_handler = InvigorateAltCostOpponentChoiceHandler()
        prep = alt_handler.prepare(host, {"controller": "p1", "source_ref": "invig_1"})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, ("p3",))
        with self.assertRaises(SemanticChoiceError):
            alt_handler.complete(prep.request, {"opponent_seat": "p2"})
        done = alt_handler.complete(prep.request, {"opponent_seat": "p3"})
        self.assertTrue(done.prepend_effects[0]["use_alternative_cost"])
        self.assertEqual(done.prepend_effects[0]["opponent_seat"], "p3")

        tgt_handler = InvigorateTargetCreatureChoiceHandler()
        self.assertEqual(legal_invigorate_creature_targets(host, "p1"), ("bear",))
        tprep = tgt_handler.prepare(host, {"controller": "p1", "source_ref": "invig_1"})
        self.assertIsNotNone(tprep.request)
        self.assertEqual(tprep.request.choice.legal_values, ("bear",))
        with self.assertRaises(SemanticChoiceError):
            tgt_handler.complete(tprep.request, {"target_ref": "opp_elf"})
        tdone = tgt_handler.complete(tprep.request, {"target_ref": "bear"})
        self.assertEqual(tdone.prepend_effects[0]["target_ref"], "bear")

        # Binder handles both ops and returns None for unknown op.
        item = StackItem(
            stack_id=1,
            ref="invig_1",
            kind="spell",
            controller="p1",
            label="Invigorate",
            card_object_id="invig_1",
            source_object_id="invig_1",
            semantic_key=INVIGORATE_PUMP_OP,
            targets=("bear",),
            context={"use_alternative_cost": True, "opponent_seat": "p3"},
        )
        alt_intents = bind_invigorate_effect(host, item, {"op": INVIGORATE_ALT_COST_OP})
        self.assertEqual(len(alt_intents), 1)
        self.assertIsInstance(alt_intents[0], InvigorateAltCostIntent)

        pump_intents = bind_invigorate_effect(host, item, {"op": INVIGORATE_PUMP_OP})
        self.assertEqual(len(pump_intents), 1)
        self.assertIsInstance(pump_intents[0], InvigoratePumpIntent)

        self.assertIsNone(bind_invigorate_effect(host, item, {"op": "unrelated_op"}))

    def test_determinism(self) -> None:
        results = []
        for _ in range(2):
            state = _make_state(include_forest=True)
            host = _StubHost(state)
            execute_invigorate_intent(
                host,
                InvigorateAltCostIntent(
                    controller="p1",
                    source_ref="invig_1",
                    use_alternative_cost=True,
                    opponent_seat="p2",
                ),
            )
            execute_invigorate_intent(
                host,
                InvigoratePumpIntent(
                    controller="p1",
                    source_ref="invig_1",
                    target_ref="bear",
                ),
            )
            self.assertEqual(len(state.stats[INVIGORATE_STATS_KEY]), 2)
            results.append(
                authoritative_state_hash(
                    {
                        "players": {
                            s: {"seat": p.seat, "life": p.life, "in_game": p.in_game, "annotations": p.annotations}
                            for s, p in state.players.items()
                        },
                        "cards": {
                            r: {"ref": c.ref, "zone": c.zone, "annotations": c.annotations}
                            for r, c in state.cards.items()
                        },
                        "stats": state.stats,
                        "events": state.events,
                    }
                )
            )
        self.assertEqual(results[0], results[1])


if __name__ == "__main__":
    unittest.main()
