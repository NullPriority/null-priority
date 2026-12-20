"""Unit tests for Vampire Lacerator and Gruul Ragebeast."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import unittest

from quorune.characteristic_evaluation import type_parts
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.upkeep_life_threshold_loss_and_etb_creature_fight import (
    GruulRagebeastChoiceHandler,
    UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_CHOICE_HANDLERS,
    VampireLaceratorChoiceHandler,
)
from quorune.semantic_runtime.upkeep_life_threshold_loss_and_etb_creature_fight import (
    GRUUL_RAGEBEAST_CAPABILITY,
    GRUUL_RAGEBEAST_OP,
    GruulRagebeastFightIntent,
    UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_INTENT_TYPES,
    UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_OPS,
    VAMPIRE_LACERATOR_CAPABILITY,
    VAMPIRE_LACERATOR_OP,
    VampireLaceratorUpkeepIntent,
    bind_upkeep_life_threshold_loss_and_etb_creature_fight_effect,
    execute_upkeep_life_threshold_loss_and_etb_creature_fight_intent,
)


@dataclass
class _StubPlayer:
    life: int = 20
    lost: bool = False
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
class _StubCard:
    ref: str
    controller: str
    name: str
    type_line: str
    zone: str = "battlefield"
    power: int = 0
    toughness: int = 0
    damage: int = 0
    phased_out: bool = False
    keywords: tuple[str, ...] = ()
    annotations: dict[str, Any] = field(default_factory=dict)

    @property
    def object_id(self) -> str:
        return self.ref


@dataclass
class _StubItem:
    ref: str
    controller: str
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)


class _StubHost:
    def __init__(
        self,
        players: dict[str, _StubPlayer],
        cards: dict[str, _StubCard] | None = None,
        turn_sequence: int = 2,
    ) -> None:
        self.players = players
        self.cards = cards or {}
        self.turn_sequence = turn_sequence
        self.events: list[tuple[Any, ...]] = []
        self.state = self

    def _log(self, *args: Any, **kwargs: Any) -> None:
        self.events.append((args, kwargs))

    def _effective_card_data(self, card: _StubCard) -> dict[str, Any]:
        return {
            "name": card.name,
            "type_line": card.type_line,
            "power": card.power,
            "toughness": card.toughness,
        }

    def _type_parts(self, type_line: str) -> tuple[Any, Any, Any]:
        return type_parts(type_line)


class VampireLaceratorTests(unittest.TestCase):
    def test_vampire_lacerator_loses_one_life_when_opponents_above_ten(self) -> None:
        host = _StubHost(
            players={"alice": _StubPlayer(life=20), "bob": _StubPlayer(life=11)},
            cards={
                "lac-1": _StubCard("lac-1", "alice", "Vampire Lacerator", "Creature — Vampire Warrior", power=2, toughness=2)
            },
            turn_sequence=3,
        )
        handler = VampireLaceratorChoiceHandler()
        item = _StubItem("lac-1", "alice")
        prep = handler.prepare(host, item, {"op": VAMPIRE_LACERATOR_OP, "controller": "alice", "source_ref": "lac-1"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        result = execute_upkeep_life_threshold_loss_and_etb_creature_fight_intent(
            host, prep.preparation_intents[0]
        )
        self.assertEqual(result["life_lost"], 1)
        self.assertEqual(host.players["alice"].life, 19)
        self.assertEqual(host.players["alice"].stats["life_lost_by_turn"]["3"], 1)
        self.assertFalse(result["opponent_at_or_below_ten"])

    def test_vampire_lacerator_boundary_ten_life_prevents_loss(self) -> None:
        host = _StubHost(
            players={"alice": _StubPlayer(life=20), "bob": _StubPlayer(life=10)},
        )
        intent = VampireLaceratorUpkeepIntent(controller="alice", source_ref="lac-1", turn_sequence=4)
        result = execute_upkeep_life_threshold_loss_and_etb_creature_fight_intent(host, intent)
        self.assertEqual(result["life_lost"], 0)
        self.assertEqual(host.players["alice"].life, 20)
        self.assertTrue(result["opponent_at_or_below_ten"])
        self.assertEqual(result["qualifying_opponents"], ("bob",))

    def test_vampire_lacerator_checks_only_at_resolution(self) -> None:
        host = _StubHost(
            players={"alice": _StubPlayer(life=20), "bob": _StubPlayer(life=15)},
        )
        handler = VampireLaceratorChoiceHandler()
        item = _StubItem("lac-1", "alice")
        prep = handler.prepare(host, item, {"op": VAMPIRE_LACERATOR_OP, "controller": "alice", "source_ref": "lac-1"})
        # Bob drops to 9 before resolution.
        host.players["bob"].life = 9
        res_saved = execute_upkeep_life_threshold_loss_and_etb_creature_fight_intent(
            host, prep.preparation_intents[0]
        )
        self.assertEqual(res_saved["life_lost"], 0)
        self.assertEqual(host.players["alice"].life, 20)

        # Conversely, Bob heals back to 12 before second trigger resolves.
        prep2 = handler.prepare(host, item, {"op": VAMPIRE_LACERATOR_OP, "controller": "alice", "source_ref": "lac-1"})
        host.players["bob"].life = 12
        res_lost = execute_upkeep_life_threshold_loss_and_etb_creature_fight_intent(
            host, prep2.preparation_intents[0]
        )
        self.assertEqual(res_lost["life_lost"], 1)
        self.assertEqual(host.players["alice"].life, 19)

    def test_vampire_lacerator_multiplayer_and_eliminated_opponent(self) -> None:
        host = _StubHost(
            players={
                "alice": _StubPlayer(life=20),
                "bob": _StubPlayer(life=18),
                "carol": _StubPlayer(life=8, lost=True),
            },
        )
        res_eliminated = execute_upkeep_life_threshold_loss_and_etb_creature_fight_intent(
            host, VampireLaceratorUpkeepIntent(controller="alice", source_ref="lac-1")
        )
        self.assertEqual(res_eliminated["life_lost"], 1)
        self.assertEqual(host.players["alice"].life, 19)

        host.players["carol"].lost = False
        res_active = execute_upkeep_life_threshold_loss_and_etb_creature_fight_intent(
            host, VampireLaceratorUpkeepIntent(controller="alice", source_ref="lac-1")
        )
        self.assertEqual(res_active["life_lost"], 0)
        self.assertEqual(host.players["alice"].life, 19)
        self.assertEqual(res_active["qualifying_opponents"], ("carol",))

    def test_vampire_lacerator_missing_controller_raises(self) -> None:
        handler = VampireLaceratorChoiceHandler()
        host = _StubHost(players={"alice": _StubPlayer(life=20)})
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(host, _StubItem("lac-1", ""), {"op": VAMPIRE_LACERATOR_OP})


class GruulRagebeastTests(unittest.TestCase):
    def test_gruul_ragebeast_mandatory_fight_deals_simultaneous_damage(self) -> None:
        host = _StubHost(
            players={"alice": _StubPlayer(life=20), "bob": _StubPlayer(life=20)},
            cards={
                "beast": _StubCard("beast", "alice", "Gruul Ragebeast", "Creature — Beast", power=6, toughness=6),
                "bear": _StubCard("bear", "bob", "Runeclaw Bear", "Creature — Bear", power=2, toughness=2),
            },
            turn_sequence=5,
        )
        handler = GruulRagebeastChoiceHandler()
        item = _StubItem("beast", "alice")
        prep = handler.prepare(
            host,
            item,
            {
                "op": GRUUL_RAGEBEAST_OP,
                "controller": "alice",
                "source_ref": "beast",
                "entering_creature_ref": "beast",
            },
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("bear",))
        self.assertEqual(prep.request.choice.minimum, 1)
        self.assertEqual(prep.request.choice.maximum, 1)

        completion = handler.complete(host, item, prep.continuation_effect, {"target_ref": "bear"})
        result = execute_upkeep_life_threshold_loss_and_etb_creature_fight_intent(
            host, completion.intents[0]
        )
        self.assertTrue(result["fought"])
        self.assertFalse(result["is_combat_damage"])
        self.assertEqual(result["entering_dealt_damage"], 6)
        self.assertEqual(result["target_dealt_damage"], 2)
        self.assertEqual(host.cards["bear"].damage, 6)
        self.assertEqual(host.cards["beast"].damage, 2)

    def test_gruul_ragebeast_removed_from_stack_when_no_legal_target(self) -> None:
        host = _StubHost(
            players={"alice": _StubPlayer(life=20), "bob": _StubPlayer(life=20)},
            cards={
                "beast": _StubCard("beast", "alice", "Gruul Ragebeast", "Creature — Beast", power=6, toughness=6),
                "hex": _StubCard(
                    "hex",
                    "bob",
                    "Slippery Bogle",
                    "Creature — Beast",
                    power=1,
                    toughness=1,
                    keywords=("hexproof",),
                ),
            },
        )
        handler = GruulRagebeastChoiceHandler()
        prep = handler.prepare(
            host,
            _StubItem("beast", "alice"),
            {
                "op": GRUUL_RAGEBEAST_OP,
                "controller": "alice",
                "source_ref": "beast",
                "entering_creature_ref": "beast",
            },
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        result = execute_upkeep_life_threshold_loss_and_etb_creature_fight_intent(
            host, prep.preparation_intents[0]
        )
        self.assertFalse(result["fought"])
        self.assertTrue(result["removed_from_stack"])
        self.assertEqual(host.cards["beast"].damage, 0)
        self.assertEqual(host.cards["hex"].damage, 0)

    def test_gruul_ragebeast_target_illegal_or_gone_fizzles_no_damage(self) -> None:
        host = _StubHost(
            players={"alice": _StubPlayer(life=20), "bob": _StubPlayer(life=20)},
            cards={
                "beast": _StubCard("beast", "alice", "Gruul Ragebeast", "Creature — Beast", power=6, toughness=6),
                "bear": _StubCard("bear", "bob", "Runeclaw Bear", "Creature — Bear", power=2, toughness=2),
            },
        )
        # Bob's bear leaves battlefield before resolution.
        host.cards["bear"].zone = "graveyard"
        res_gone = execute_upkeep_life_threshold_loss_and_etb_creature_fight_intent(
            host,
            GruulRagebeastFightIntent(
                controller="alice",
                source_ref="beast",
                entering_creature_ref="beast",
                target_ref="bear",
            ),
        )
        self.assertFalse(res_gone["fought"])
        self.assertTrue(res_gone["fizzled"])
        self.assertEqual(host.cards["beast"].damage, 0)
        self.assertEqual(host.cards["bear"].damage, 0)

        # Bear returns, but alice gains control before resolution (no longer opponent's creature).
        host.cards["bear"].zone = "battlefield"
        host.cards["bear"].controller = "alice"
        res_ctrl = execute_upkeep_life_threshold_loss_and_etb_creature_fight_intent(
            host,
            GruulRagebeastFightIntent(
                controller="alice",
                source_ref="beast",
                entering_creature_ref="beast",
                target_ref="bear",
            ),
        )
        self.assertFalse(res_ctrl["fought"])
        self.assertTrue(res_ctrl["fizzled"])
        self.assertEqual(host.cards["beast"].damage, 0)
        self.assertEqual(host.cards["bear"].damage, 0)

    def test_gruul_ragebeast_entering_creature_leaves_no_damage(self) -> None:
        host = _StubHost(
            players={"alice": _StubPlayer(life=20), "bob": _StubPlayer(life=20)},
            cards={
                "beast": _StubCard("beast", "alice", "Gruul Ragebeast", "Creature — Beast", power=6, toughness=6),
                "ally": _StubCard("ally", "alice", "Elvish Mystic", "Creature — Elf Druid", power=1, toughness=1, zone="graveyard"),
                "bear": _StubCard("bear", "bob", "Runeclaw Bear", "Creature — Bear", power=2, toughness=2),
            },
        )
        result = execute_upkeep_life_threshold_loss_and_etb_creature_fight_intent(
            host,
            GruulRagebeastFightIntent(
                controller="alice",
                source_ref="beast",
                entering_creature_ref="ally",
                target_ref="bear",
            ),
        )
        self.assertFalse(result["fought"])
        self.assertFalse(result["fizzled"])
        self.assertEqual(result["outcome"], "entering_creature_missing_at_resolution")
        self.assertEqual(host.cards["ally"].damage, 0)
        self.assertEqual(host.cards["bear"].damage, 0)

    def test_gruul_ragebeast_invalid_choice_and_binding_exports(self) -> None:
        registry = SemanticChoiceRegistry(())
        for handler in UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_CHOICE_HANDLERS:
            registry.register(handler)

        self.assertEqual(
            UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_OPS,
            frozenset({VAMPIRE_LACERATOR_OP, GRUUL_RAGEBEAST_OP}),
        )
        self.assertEqual(
            len(UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_INTENT_TYPES),
            2,
        )

        host = _StubHost(
            players={"alice": _StubPlayer(life=20), "bob": _StubPlayer(life=20)},
            cards={
                "beast": _StubCard("beast", "alice", "Gruul Ragebeast", "Creature — Beast", power=6, toughness=6),
                "bear": _StubCard("bear", "bob", "Runeclaw Bear", "Creature — Bear", power=2, toughness=2),
            },
        )
        item = _StubItem("beast", "alice", targets=("bear",), context={"entering_creature_ref": "beast"})
        bound = bind_upkeep_life_threshold_loss_and_etb_creature_fight_effect(
            host, item, {"op": GRUUL_RAGEBEAST_OP}
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["target_ref"], "bear")
        self.assertEqual(bound["entering_creature_ref"], "beast")

        handler = GruulRagebeastChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host,
                item,
                {
                    "controller": "alice",
                    "source_ref": "beast",
                    "entering_creature_ref": "beast",
                    "legal_refs": ("bear",),
                },
                {"target_ref": "not-legal"},
            )


if __name__ == "__main__":
    unittest.main()
