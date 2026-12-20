"""Unit tests for Grisly Spectacle and Leyline Phantom semantic handlers."""
from __future__ import annotations

import json
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from quorune.characteristic_evaluation import type_parts
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.nonartifact_destroy_mill_and_combat_bounce import (
    GrislySpectacleChoiceHandler,
    LeylinePhantomChoiceHandler,
    register_nonartifact_destroy_mill_and_combat_bounce_choices,
)
from quorune.semantic_runtime.nonartifact_destroy_mill_and_combat_bounce import (
    GRISLY_SPECTACLE_CAPABILITY,
    GRISLY_SPECTACLE_EVENT,
    GRISLY_SPECTACLE_NAME,
    GRISLY_SPECTACLE_OP,
    GRISLY_SPECTACLE_ORACLE_ID,
    GRISLY_SPECTACLE_STATS_KEY,
    GrislySpectacleIntent,
    LEYLINE_PHANTOM_CAPABILITY,
    LEYLINE_PHANTOM_EVENT,
    LEYLINE_PHANTOM_NAME,
    LEYLINE_PHANTOM_OP,
    LEYLINE_PHANTOM_ORACLE_ID,
    LEYLINE_PHANTOM_STATS_KEY,
    LeylinePhantomBounceIntent,
    bind_nonartifact_destroy_mill_and_combat_bounce_effect,
    execute_nonartifact_destroy_mill_and_combat_bounce_intent,
    is_nonartifact_creature_on_battlefield,
    legal_nonartifact_creature_refs,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = (
    REPO_ROOT
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "nonartifact_destroy_mill_and_combat_bounce.json"
)


@dataclass
class _FakeCard:
    ref: str
    object_id: str
    name: str
    owner: str
    controller: str
    zone: str = "battlefield"
    type_line: str = "Creature — Beast"
    power: int = 0
    toughness: int = 0
    tapped: bool = False
    marked_damage: int = 0
    phased_out: bool = False
    counters: dict[str, int] = field(default_factory=dict)
    annotations: dict[str, Any] = field(default_factory=dict)
    keywords: tuple[str, ...] = ()


@dataclass
class _FakePlayer:
    seat: str
    life: int = 40
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
        }
    )
    stats: dict[str, Any] = field(default_factory=dict)
    eliminated: bool = False


class _FakeState:
    def __init__(
        self,
        players: dict[str, _FakePlayer],
        cards: list[_FakeCard],
        *,
        turn_order: tuple[str, ...] = ("p1", "p2"),
    ) -> None:
        self.players = players
        self.cards: dict[str, _FakeCard] = {c.object_id: c for c in cards}
        self.turn_order = turn_order
        self.graveyard: list[str] = []
        self.events: list[tuple[str, str, str, dict[str, Any]]] = []
        self.card_db = None

    def _effective_card_data(self, card: _FakeCard) -> dict[str, Any]:
        return {
            "name": card.name,
            "type_line": card.type_line,
            "power": str(card.power),
            "toughness": str(card.toughness),
            "keywords": list(card.keywords),
        }

    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]:
        return type_parts(type_line)


class _FakeHost:
    def __init__(self, state: _FakeState) -> None:
        self.state = state
        self.card_db = None

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any],
    ) -> None:
        self.state.events.append((actor, code, summary, dict(details)))

    def _effective_card_data(self, card: _FakeCard) -> dict[str, Any]:
        return self.state._effective_card_data(card)

    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]:
        return self.state._type_parts(type_line)

    def _public_object_query_result(
        self,
        card: _FakeCard,
        _maximum_layer: Any = None,
    ) -> Any:
        plus = int(card.counters.get("+1/+1", 0) or 0)
        minus = int(card.counters.get("-1/-1", 0) or 0)
        bonus = int(card.annotations.get("power_bonus", 0) or 0)
        return SimpleNamespace(effective_power=card.power + plus - minus + bonus)


def _make_library_cards(seat: str, count: int) -> tuple[list[_FakeCard], list[str]]:
    cards: list[_FakeCard] = []
    ids: list[str] = []
    for idx in range(count):
        oid = f"lib_{seat}_{idx}"
        cards.append(
            _FakeCard(
                ref=oid,
                object_id=oid,
                name=f"Lib Card {idx}",
                owner=seat,
                controller=seat,
                zone="library",
                type_line="Sorcery",
            )
        )
        ids.append(oid)
    return cards, ids


def _make_basic_env(
    *,
    extra_cards: list[_FakeCard] | None = None,
    lib_sizes: dict[str, int] | None = None,
    turn_order: tuple[str, ...] = ("p1", "p2"),
) -> _FakeHost:
    sizes = lib_sizes or {s: 6 for s in turn_order}
    players = {seat: _FakePlayer(seat=seat) for seat in turn_order}
    cards: list[_FakeCard] = []
    for seat in turn_order:
        lib_cards, lib_ids = _make_library_cards(seat, sizes.get(seat, 0))
        cards.extend(lib_cards)
        players[seat].zones["library"] = list(lib_ids)
    for card in extra_cards or ():
        cards.append(card)
        pstate = players.get(card.controller)
        if pstate is not None:
            zlist = pstate.zones.setdefault(card.zone, [])
            if card.object_id not in zlist:
                zlist.append(card.object_id)
    return _FakeHost(_FakeState(players, cards, turn_order=turn_order))


class TestGrislySpectacleAndLeylinePhantom(unittest.TestCase):
    def test_wire_spec_structure_and_choice_registration(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_card = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(GRISLY_SPECTACLE_NAME, by_card)
        self.assertIn(LEYLINE_PHANTOM_NAME, by_card)
        self.assertEqual(
            by_card[GRISLY_SPECTACLE_NAME]["nodes"][0]["effects"][0]["op"],
            GRISLY_SPECTACLE_OP,
        )
        # Leyline Phantom match must omit parenthetical reminder text.
        lp_match = by_card[LEYLINE_PHANTOM_NAME]["nodes"][0]["match"]["startswith"]
        self.assertNotIn("(", lp_match)
        self.assertNotIn(")", lp_match)
        self.assertEqual(
            by_card[LEYLINE_PHANTOM_NAME]["nodes"][0]["effects"][0]["op"],
            LEYLINE_PHANTOM_OP,
        )

        registry = SemanticChoiceRegistry(())
        register_nonartifact_destroy_mill_and_combat_bounce_choices(registry)
        self.assertIsInstance(
            registry.handler_for_operation(GRISLY_SPECTACLE_OP),
            GrislySpectacleChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(LEYLINE_PHANTOM_OP),
            LeylinePhantomChoiceHandler,
        )
        self.assertEqual(
            GrislySpectacleChoiceHandler().capability_dependencies,
            (GRISLY_SPECTACLE_CAPABILITY,),
        )
        self.assertEqual(
            LeylinePhantomChoiceHandler().capability_dependencies,
            (LEYLINE_PHANTOM_CAPABILITY,),
        )
        self.assertEqual(GRISLY_SPECTACLE_ORACLE_ID, "8c83d21a-6138-409f-8e00-75dcd14388e2")
        self.assertEqual(LEYLINE_PHANTOM_ORACLE_ID, "af642b8d-a085-4a07-8a1d-ca385d4700f7")

    def test_grisly_spectacle_destroys_nonartifact_and_mills_last_known_power(self) -> None:
        beast = _FakeCard(
            ref="beast_1",
            object_id="oid_beast_1",
            name="Rumbling Baloth",
            owner="p2",
            controller="p2",
            type_line="Creature — Beast",
            power=4,
            toughness=4,
            counters={"+1/+1": 1},
        )
        host = _make_basic_env(extra_cards=[beast], lib_sizes={"p1": 4, "p2": 6})
        item = SimpleNamespace(controller="p1", ref="spell_gs", targets=("beast_1",), context={})
        bound = bind_nonartifact_destroy_mill_and_combat_bounce_effect(
            host, item, {"op": GRISLY_SPECTACLE_OP}
        )
        self.assertIsNotNone(bound)
        prep = GrislySpectacleChoiceHandler().prepare(host, item, bound)
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)

        actor, details = execute_nonartifact_destroy_mill_and_combat_bounce_intent(
            host, prep.preparation_intents[0]
        )
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertTrue(details["destroyed"])
        self.assertEqual(beast.zone, "graveyard")
        self.assertEqual(details["raw_power"], 5)
        self.assertEqual(details["milled_count"], 5)
        self.assertEqual(len(host.state.players["p2"].zones["library"]), 1)
        self.assertEqual(host.state.players["p1"].stats[GRISLY_SPECTACLE_STATS_KEY][0]["milled_count"], 5)
        self.assertEqual(host.state.events[-1][1], GRISLY_SPECTACLE_EVENT)

    def test_grisly_spectacle_rejects_artifact_creature_and_phased_out_targets(self) -> None:
        golem = _FakeCard(
            ref="golem_1",
            object_id="oid_golem_1",
            name="Iron Golem",
            owner="p2",
            controller="p2",
            type_line="Artifact Creature — Golem",
            power=3,
            toughness=3,
        )
        phased = _FakeCard(
            ref="phased_1",
            object_id="oid_phased_1",
            name="Phased Bear",
            owner="p2",
            controller="p2",
            type_line="Creature — Bear",
            power=2,
            toughness=2,
            phased_out=True,
        )
        valid = _FakeCard(
            ref="bear_1",
            object_id="oid_bear_1",
            name="Grizzly Bears",
            owner="p2",
            controller="p2",
            type_line="Creature — Bear",
            power=2,
            toughness=2,
        )
        host = _make_basic_env(extra_cards=[golem, phased, valid])
        self.assertFalse(is_nonartifact_creature_on_battlefield(host, golem))
        self.assertFalse(is_nonartifact_creature_on_battlefield(host, phased))
        self.assertEqual(legal_nonartifact_creature_refs(host), ("bear_1",))

        handler = GrislySpectacleChoiceHandler()
        item = SimpleNamespace(controller="p1", ref="spell_gs", targets=(), context={})
        prep = handler.prepare(host, item, {"op": GRISLY_SPECTACLE_OP, "controller": "p1"})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("bear_1",))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, prep.request, prep.continuation_effect, {"target_ref": "golem_1"})

        comp = handler.complete(host, prep.request, prep.continuation_effect, {"target_ref": "bear_1"})
        self.assertEqual(comp.intents[0].target_ref, "bear_1")

    def test_grisly_spectacle_fizzles_with_no_mill_when_target_becomes_artifact(self) -> None:
        creature = _FakeCard(
            ref="target_1",
            object_id="oid_target_1",
            name="Memnite Candidate",
            owner="p2",
            controller="p2",
            type_line="Artifact Creature — Construct",
            power=4,
            toughness=4,
        )
        host = _make_basic_env(extra_cards=[creature], lib_sizes={"p1": 4, "p2": 5})
        intent = GrislySpectacleIntent(
            controller="p1",
            source_ref="spell_gs",
            target_ref="target_1",
            had_target=True,
        )
        _actor, details = execute_nonartifact_destroy_mill_and_combat_bounce_intent(host, intent)
        self.assertTrue(details["fizzled"])
        self.assertFalse(details["destroyed"])
        self.assertEqual(details["milled_count"], 0)
        self.assertEqual(creature.zone, "battlefield")
        self.assertEqual(len(host.state.players["p2"].zones["library"]), 5)

    def test_grisly_spectacle_indestructible_and_regeneration_still_mill(self) -> None:
        ind = _FakeCard(
            ref="ind_1",
            object_id="oid_ind_1",
            name="Indestructible Knight",
            owner="p2",
            controller="p2",
            type_line="Creature — Knight",
            power=3,
            toughness=3,
            annotations={"indestructible": True},
        )
        regen = _FakeCard(
            ref="regen_1",
            object_id="oid_regen_1",
            name="Regenerating Troll",
            owner="p2",
            controller="p2",
            type_line="Creature — Troll",
            power=2,
            toughness=2,
            annotations={"regeneration_shields": 1},
            marked_damage=1,
        )
        host = _make_basic_env(extra_cards=[ind, regen], lib_sizes={"p1": 3, "p2": 7})

        _, d_ind = execute_nonartifact_destroy_mill_and_combat_bounce_intent(
            host,
            GrislySpectacleIntent(controller="p1", source_ref="gs_1", target_ref="ind_1", had_target=True),
        )
        self.assertFalse(d_ind["fizzled"])
        self.assertFalse(d_ind["destroyed"])
        self.assertEqual(d_ind["survive_reason"], "indestructible")
        self.assertEqual(d_ind["milled_count"], 3)
        self.assertEqual(ind.zone, "battlefield")

        _, d_reg = execute_nonartifact_destroy_mill_and_combat_bounce_intent(
            host,
            GrislySpectacleIntent(controller="p1", source_ref="gs_2", target_ref="regen_1", had_target=True),
        )
        self.assertFalse(d_reg["destroyed"])
        self.assertEqual(d_reg["survive_reason"], "regenerated")
        self.assertTrue(regen.tapped)
        self.assertEqual(regen.marked_damage, 0)
        self.assertEqual(regen.annotations["regeneration_shields"], 0)
        self.assertEqual(d_reg["milled_count"], 2)
        self.assertEqual(len(host.state.players["p2"].zones["library"]), 2)

    def test_grisly_spectacle_negative_power_mills_zero_and_oversized_mills_all(self) -> None:
        neg = _FakeCard(
            ref="neg_1",
            object_id="oid_neg_1",
            name="Shrunken Elf",
            owner="p2",
            controller="p2",
            type_line="Creature — Elf",
            power=1,
            toughness=1,
            counters={"-1/-1": 3},
        )
        huge = _FakeCard(
            ref="huge_1",
            object_id="oid_huge_1",
            name="Colossal Wurm",
            owner="p2",
            controller="p2",
            type_line="Creature — Wurm",
            power=10,
            toughness=10,
        )
        host = _make_basic_env(extra_cards=[neg, huge], lib_sizes={"p1": 3, "p2": 3})

        _, d_neg = execute_nonartifact_destroy_mill_and_combat_bounce_intent(
            host,
            GrislySpectacleIntent(controller="p1", source_ref="gs_neg", target_ref="neg_1", had_target=True),
        )
        self.assertTrue(d_neg["destroyed"])
        self.assertEqual(d_neg["raw_power"], -2)
        self.assertEqual(d_neg["milled_count"], 0)
        self.assertEqual(len(host.state.players["p2"].zones["library"]), 3)

        _, d_huge = execute_nonartifact_destroy_mill_and_combat_bounce_intent(
            host,
            GrislySpectacleIntent(controller="p1", source_ref="gs_huge", target_ref="huge_1", had_target=True),
        )
        self.assertTrue(d_huge["destroyed"])
        self.assertEqual(d_huge["mill_requested"], 10)
        self.assertEqual(d_huge["milled_count"], 3)
        self.assertEqual(len(host.state.players["p2"].zones["library"]), 0)

    def test_grisly_spectacle_multiplayer_mills_controller_not_owner(self) -> None:
        stolen = _FakeCard(
            ref="stolen_1",
            object_id="oid_stolen_1",
            name="Borrowed Giant",
            owner="p2",
            controller="p3",
            type_line="Creature — Giant",
            power=3,
            toughness=3,
        )
        host = _make_basic_env(
            extra_cards=[stolen],
            lib_sizes={"p1": 4, "p2": 5, "p3": 5},
            turn_order=("p1", "p2", "p3"),
        )
        _, details = execute_nonartifact_destroy_mill_and_combat_bounce_intent(
            host,
            GrislySpectacleIntent(controller="p1", source_ref="gs_mp", target_ref="stolen_1", had_target=True),
        )
        self.assertTrue(details["destroyed"])
        self.assertEqual(stolen.zone, "graveyard")
        self.assertEqual(stolen.controller, "p2")
        self.assertEqual(details["target_controller"], "p3")
        self.assertEqual(len(host.state.players["p2"].zones["library"]), 5)
        self.assertEqual(len(host.state.players["p3"].zones["library"]), 2)

    def test_leyline_phantom_returns_to_owners_hand_when_surviving_combat(self) -> None:
        phantom = _FakeCard(
            ref="lp_1",
            object_id="oid_lp_1",
            name=LEYLINE_PHANTOM_NAME,
            owner="p1",
            controller="p2",
            type_line="Creature — Illusion",
            power=5,
            toughness=5,
            tapped=True,
            marked_damage=2,
        )
        host = _make_basic_env(extra_cards=[phantom], turn_order=("p1", "p2", "p3"))
        item = SimpleNamespace(
            controller="p2",
            ref="lp_1",
            targets=(),
            context={"damage_amount": 5, "is_combat_damage": True, "expected_object_id": "oid_lp_1"},
        )
        bound = bind_nonartifact_destroy_mill_and_combat_bounce_effect(
            host, item, {"op": LEYLINE_PHANTOM_OP}
        )
        prep = LeylinePhantomChoiceHandler().prepare(host, item, bound)
        self.assertIsNone(prep.request)
        actor, details = execute_nonartifact_destroy_mill_and_combat_bounce_intent(
            host, prep.preparation_intents[0]
        )
        self.assertEqual(actor, "p2")
        self.assertTrue(details["returned"])
        self.assertEqual(details["owner"], "p1")
        self.assertEqual(phantom.zone, "hand")
        self.assertEqual(phantom.controller, "p1")
        self.assertFalse(phantom.tapped)
        self.assertEqual(phantom.marked_damage, 0)
        self.assertIn("oid_lp_1", host.state.players["p1"].zones["hand"])
        self.assertNotIn("oid_lp_1", host.state.players["p2"].zones["hand"])
        self.assertEqual(host.state.events[-1][1], LEYLINE_PHANTOM_EVENT)

    def test_leyline_phantom_does_not_return_if_died_noncombat_or_zero_damage(self) -> None:
        dead_phantom = _FakeCard(
            ref="lp_dead",
            object_id="oid_lp_dead",
            name=LEYLINE_PHANTOM_NAME,
            owner="p1",
            controller="p1",
            zone="graveyard",
            type_line="Creature — Illusion",
            power=5,
            toughness=5,
        )
        live_phantom = _FakeCard(
            ref="lp_live",
            object_id="oid_lp_live",
            name=LEYLINE_PHANTOM_NAME,
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Creature — Illusion",
            power=5,
            toughness=5,
        )
        host = _make_basic_env(extra_cards=[dead_phantom, live_phantom])

        _, d_dead = execute_nonartifact_destroy_mill_and_combat_bounce_intent(
            host,
            LeylinePhantomBounceIntent(
                controller="p1", source_ref="lp_dead", damage_amount=5, is_combat_damage=True
            ),
        )
        self.assertFalse(d_dead["returned"])
        self.assertEqual(d_dead["reason"], "did_not_survive_combat")

        _, d_noncombat = execute_nonartifact_destroy_mill_and_combat_bounce_intent(
            host,
            LeylinePhantomBounceIntent(
                controller="p1", source_ref="lp_live", damage_amount=5, is_combat_damage=False
            ),
        )
        self.assertFalse(d_noncombat["returned"])
        self.assertEqual(d_noncombat["reason"], "not_combat_damage")
        self.assertEqual(live_phantom.zone, "battlefield")

        _, d_zero = execute_nonartifact_destroy_mill_and_combat_bounce_intent(
            host,
            LeylinePhantomBounceIntent(
                controller="p1", source_ref="lp_live", damage_amount=0, is_combat_damage=True
            ),
        )
        self.assertFalse(d_zero["returned"])
        self.assertEqual(d_zero["reason"], "zero_damage")
        self.assertEqual(live_phantom.zone, "battlefield")

        _, d_changed = execute_nonartifact_destroy_mill_and_combat_bounce_intent(
            host,
            LeylinePhantomBounceIntent(
                controller="p1",
                source_ref="lp_live",
                damage_amount=5,
                is_combat_damage=True,
                expected_object_id="oid_other_incarnation",
            ),
        )
        self.assertFalse(d_changed["returned"])
        self.assertEqual(d_changed["reason"], "object_changed")
        self.assertEqual(live_phantom.zone, "battlefield")

        self.assertEqual(
            len(host.state.players["p1"].stats[LEYLINE_PHANTOM_STATS_KEY]),
            4,
        )

    def test_leyline_phantom_replay_and_handler_complete_smoke(self) -> None:
        def run_once() -> list[tuple[str, str, str, dict[str, Any]]]:
            phantom = _FakeCard(
                ref="lp_rep",
                object_id="oid_lp_rep",
                name=LEYLINE_PHANTOM_NAME,
                owner="p1",
                controller="p1",
                type_line="Creature — Illusion",
                power=5,
                toughness=5,
            )
            host = _make_basic_env(extra_cards=[phantom])
            handler = LeylinePhantomChoiceHandler()
            comp = handler.complete(
                host,
                None,
                {
                    "controller": "p1",
                    "source_ref": "lp_rep",
                    "damage_amount": 5,
                    "is_combat_damage": True,
                },
                {},
            )
            execute_nonartifact_destroy_mill_and_combat_bounce_intent(host, comp.intents[0])
            return host.state.events

        self.assertEqual(run_once(), run_once())


if __name__ == "__main__":
    unittest.main()
