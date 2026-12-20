"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-130`` (``p2-b4-10``).

Covers 2 cards:
1. Sigardian Zealot (``30aecffc-bbbf-44d0-8002-0ee5982f27b9``, ``{4}{G}``
   Creature — Human Cleric, ``3/3``)
   - ``At the beginning of combat on your turn, choose any number of creatures
     with different powers. Each of them gets +X/+X and gains vigilance until
     end of turn, where X is this creature's power.``

2. Undead Alchemist (``3807e6fe-0555-4b09-aef2-efd58abaf669``, ``{3}{U}``
   Creature — Zombie, ``4/2``)
   - ``If a Zombie you control would deal combat damage to a player, instead
     that player mills that many cards.``
   - ``Whenever a creature card is put into an opponent's graveyard from their
     library, exile that card and create a 2/2 black Zombie creature token.``
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.characteristic_evaluation import effective_power, effective_toughness
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from quorune.semantic_runtime.p2_b4_10_runtime import (
    P2_B4_10_CAPABILITIES,
    P2_B4_10_OPS,
    SIGARDIAN_ZEALOT_CAPABILITY,
    SIGARDIAN_ZEALOT_EVENT,
    SIGARDIAN_ZEALOT_NAME,
    SIGARDIAN_ZEALOT_OP,
    SIGARDIAN_ZEALOT_ORACLE_ID,
    UNDEAD_ALCHEMIST_COMBAT_MILL_CAPABILITY,
    UNDEAD_ALCHEMIST_COMBAT_MILL_EVENT,
    UNDEAD_ALCHEMIST_COMBAT_MILL_OP,
    UNDEAD_ALCHEMIST_EXILE_ZOMBIE_CAPABILITY,
    UNDEAD_ALCHEMIST_EXILE_ZOMBIE_EVENT,
    UNDEAD_ALCHEMIST_EXILE_ZOMBIE_OP,
    UNDEAD_ALCHEMIST_NAME,
    UNDEAD_ALCHEMIST_ORACLE_ID,
    SigardianZealotCombatIntent,
    UndeadAlchemistCombatMillIntent,
    UndeadAlchemistExileZombieIntent,
    bind_p2_b4_10_effect,
    clear_sigardian_zealot_eot_buffs,
    execute_p2_b4_10_intent,
    queue_sigardian_zealot_combat_triggers,
    queue_undead_alchemist_triggers_for_card,
    replace_zombie_combat_damage_with_mill,
    sigardian_zealot_eligible_creatures,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_10.json"

_GRIZZLY_BEARS_ORACLE_ID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
_ISAMARU_ORACLE_ID = "cfb756dd-6fe1-430a-8f04-8b10cac62a86"
_CRAW_WURM_ORACLE_ID = "6a462a69-3e42-41de-a3aa-a488d9f38d69"
_WALKING_CORPSE_ORACLE_ID = "fea95888-e16a-4209-9cd4-623f7f4d2f67"
_GRAVECRAWLER_ORACLE_ID = "09ff28b1-b6c9-48e6-b12e-2f0e644f709f"
_FOREST_ORACLE_ID = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"
_ISLAND_ORACLE_ID = "b2c6aa39-2d2a-459c-a555-fb48ba993373"
_PLAINS_ORACLE_ID = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"
_SWAMP_ORACLE_ID = "56719f6a-1a6c-4c0a-8d21-18f7d7350b68"


def _cloned_registry_with_sb130_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in P2_B4_10_CAPABILITIES:
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=[],
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _build_engine(
    db: CardDatabase,
    *,
    seats: tuple[str, ...] = ("A", "B"),
    seed: int = 130,
) -> CommanderEngine:
    decks = {}
    for seat in seats:
        if seat == "A":
            cmd_name, cmd_qty = SIGARDIAN_ZEALOT_NAME, 1
            entries = (
                DeckEntry(cmd_name, cmd_qty, "commander"),
                DeckEntry(UNDEAD_ALCHEMIST_NAME, 1, "mainboard"),
                DeckEntry("Walking Corpse", 1, "mainboard"),
                DeckEntry("Gravecrawler", 1, "mainboard"),
                DeckEntry("Grizzly Bears", 1, "mainboard"),
                DeckEntry("Craw Wurm", 1, "mainboard"),
                DeckEntry("Forest", 50, "mainboard"),
                DeckEntry("Island", 44, "mainboard"),
            )
            decks[seat] = DeckDefinition(f"Deck {seat}", entries, (cmd_name,))
        else:
            cmd_name, cmd_qty = "Isamaru, Hound of Konda", 1
            entries = (
                DeckEntry(cmd_name, cmd_qty, "commander"),
                DeckEntry("Grizzly Bears", 1, "mainboard"),
                DeckEntry("Craw Wurm", 1, "mainboard"),
                DeckEntry("Plains", 97, "mainboard"),
            )
            decks[seat] = DeckDefinition(f"Deck {seat}", entries, (cmd_name,))
    return CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
    )


def _place_on_battlefield(
    engine: CommanderEngine,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    owner: str,
    controller: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=ctrl,
        zone="battlefield",
        annotations=dict(annotations or {}),
    )
    engine.state.cards[object_id] = card
    bf = engine.state.players[ctrl].zones["battlefield"]
    if object_id not in bf:
        bf.append(object_id)
    return card


def _place_in_zone(
    engine: CommanderEngine,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    owner: str,
    zone: str,
    position: str = "top",
    annotations: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=owner,
        zone=zone,
        annotations=dict(annotations or {}),
    )
    engine.state.cards[object_id] = card
    zlist = engine.state.players[owner].zones[zone]
    if object_id not in zlist:
        if position == "top":
            zlist.append(object_id)
        else:
            zlist.insert(0, object_id)
    return card


def _fake_choice_context(actor: str, stack_ref: str = "st-1", active_seats=("A", "B")):
    return SimpleNamespace(
        actor=actor,
        stack_controller=actor,
        stack_ref=stack_ref,
        query=SimpleNamespace(active_seats=tuple(active_seats)),
    )


class TestP2SB130(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registration_p2_sb_130(self) -> None:
        raw = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        by_name = {h["card_name"]: h for h in raw["handlers"]}
        self.assertEqual(set(by_name), {SIGARDIAN_ZEALOT_NAME, UNDEAD_ALCHEMIST_NAME})
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        loaded = load_p2_wire_spec_handlers()
        loaded_faces = set().union(*(h.face_names for h in loaded))
        self.assertIn(SIGARDIAN_ZEALOT_NAME, loaded_faces)
        self.assertIn(UNDEAD_ALCHEMIST_NAME, loaded_faces)

        cap_reg = _cloned_registry_with_sb130_trusted()
        for cap_id in P2_B4_10_CAPABILITIES:
            self.assertEqual(cap_reg.capability(cap_id)["status"], "trusted")

        sem_reg = SemanticRegistry(cap_reg)
        self.assertIsNotNone(sem_reg)

        choice_reg = default_semantic_choice_registry()
        for op in P2_B4_10_OPS:
            self.assertIsNotNone(choice_reg.handler_for_operation(op))

    def test_sigardian_zealot_binder_and_choice_distinct_powers_p2_sb_130(self) -> None:
        engine = _build_engine(self.db)
        zealot = _place_on_battlefield(
            engine,
            object_id="z-1",
            ref="obj-z-1",
            oracle_id=SIGARDIAN_ZEALOT_ORACLE_ID,
            name=SIGARDIAN_ZEALOT_NAME,
            owner="A",
        )
        bear_a = _place_on_battlefield(
            engine,
            object_id="b-1",
            ref="obj-b-1",
            oracle_id=_GRIZZLY_BEARS_ORACLE_ID,
            name="Grizzly Bears",
            owner="A",
        )
        dog_b = _place_on_battlefield(
            engine,
            object_id="d-1",
            ref="obj-d-1",
            oracle_id=_ISAMARU_ORACLE_ID,
            name="Isamaru, Hound of Konda",
            owner="B",
        )
        wurm_b = _place_on_battlefield(
            engine,
            object_id="w-1",
            ref="obj-w-1",
            oracle_id=_CRAW_WURM_ORACLE_ID,
            name="Craw Wurm",
            owner="B",
        )

        item = StackItem(
            ref="st-zealot",
            stack_id="stack-zealot",
            label="Sigardian Zealot trigger",
            kind="trigger",
            controller="A",
            card_object_id=None,
            source_ref=zealot.ref,
        )
        bound = bind_p2_b4_10_effect(
            engine,
            item,
            {"op": SIGARDIAN_ZEALOT_OP, "p2_b4_10_version": 1},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["controller"], "A")
        self.assertEqual(bound["stack_ref"], "st-zealot")

        eligible = sigardian_zealot_eligible_creatures(engine)
        self.assertEqual(len(eligible), 4)

        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(SIGARDIAN_ZEALOT_OP)
        effect = {
            **bound,
            "source_object_id": zealot.object_id,
            "is_own_turn": True,
            "x_power": 3,
            "eligible_refs": [e["ref"] for e in eligible],
            "eligible_object_ids": [e["object_id"] for e in eligible],
            "eligible_powers": [e["power"] for e in eligible],
        }
        ctx = _fake_choice_context("A", stack_ref="st-zealot")
        prep = handler.prepare(effect, ctx)
        self.assertIsInstance(prep, SemanticChoicePreparation)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 0)

        # Reject two creatures with the same power (Grizzly Bears 2/2 and Isamaru 2/2).
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep.continuation_effect,
                {"chosen_refs": [bear_a.ref, dog_b.ref]},
                ctx,
            )

        # Accept creatures with pairwise distinct powers: 2, 3, 6 (including opponent's creature).
        completion = handler.complete(
            prep.continuation_effect,
            {"chosen_refs": [bear_a.ref, zealot.ref, wurm_b.ref]},
            ctx,
        )
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, SigardianZealotCombatIntent)

        actor, res = execute_p2_b4_10_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertEqual(res["x_power"], 3)
        self.assertEqual(res["buffed_count"], 3)
        self.assertEqual(effective_power(engine.state, self.db, bear_a, _maximum_layer=None), 5)
        self.assertEqual(effective_toughness(engine.state, self.db, bear_a, _maximum_layer=None), 5)
        self.assertIn("vigilance", bear_a.annotations.get("keywords", []))
        self.assertEqual(effective_power(engine.state, self.db, zealot, _maximum_layer=None), 6)
        self.assertEqual(effective_power(engine.state, self.db, wurm_b, _maximum_layer=None), 9)
        self.assertEqual(effective_power(engine.state, self.db, dog_b, _maximum_layer=None), 2)
        self.assertNotIn("vigilance", dog_b.annotations.get("keywords", []))
        self.assertTrue(
            any(ev.code == SIGARDIAN_ZEALOT_EVENT for ev in engine.state.events)
        )

        # Cleanup at end of turn restores P/T and removes granted vigilance.
        cleared = clear_sigardian_zealot_eot_buffs(engine.state, engine.state.turn_sequence)
        self.assertEqual(cleared, 3)
        self.assertEqual(effective_power(engine.state, self.db, bear_a, _maximum_layer=None), 2)
        self.assertNotIn("vigilance", bear_a.annotations.get("keywords", []))

    def test_sigardian_zealot_queue_and_choose_zero_p2_sb_130(self) -> None:
        engine = _build_engine(self.db)
        _place_on_battlefield(
            engine,
            object_id="z-q",
            ref="obj-z-q",
            oracle_id=SIGARDIAN_ZEALOT_ORACLE_ID,
            name=SIGARDIAN_ZEALOT_NAME,
            owner="A",
        )
        queued = queue_sigardian_zealot_combat_triggers(engine, "A")
        self.assertEqual(len(queued), 1)
        self.assertIsNone(queued[0].card_object_id)
        # Opponent does not get a trigger.
        self.assertEqual(queue_sigardian_zealot_combat_triggers(engine, "B"), [])

        # Choosing 0 creatures is legal ("any number").
        handler = default_semantic_choice_registry().handler_for_operation(SIGARDIAN_ZEALOT_OP)
        ctx = _fake_choice_context("A", stack_ref=queued[0].ref)
        prep = handler.prepare(
            {
                "op": SIGARDIAN_ZEALOT_OP,
                "p2_b4_10_version": 1,
                "controller": "A",
                "is_own_turn": False,
                "eligible_refs": ["obj-z-q"],
                "eligible_object_ids": ["z-q"],
                "eligible_powers": [3],
            },
            ctx,
        )
        self.assertIsInstance(prep.auto_continue, AutoContinue)

    def test_undead_alchemist_replaces_zombie_combat_damage_and_triggers_p2_sb_130(self) -> None:
        engine = _build_engine(self.db)
        alchemist = _place_on_battlefield(
            engine,
            object_id="ua-1",
            ref="obj-ua-1",
            oracle_id=UNDEAD_ALCHEMIST_ORACLE_ID,
            name=UNDEAD_ALCHEMIST_NAME,
            owner="A",
        )
        zombie = _place_on_battlefield(
            engine,
            object_id="zm-1",
            ref="obj-zm-1",
            oracle_id=_WALKING_CORPSE_ORACLE_ID,
            name="Walking Corpse",
            owner="A",
        )
        non_zombie = _place_on_battlefield(
            engine,
            object_id="nz-1",
            ref="obj-nz-1",
            oracle_id=_GRIZZLY_BEARS_ORACLE_ID,
            name="Grizzly Bears",
            owner="A",
        )

        # Put 2 known cards on top of B's library: 1 land + 1 creature.
        b_lib = engine.state.players["B"].zones["library"]
        b_lib.clear()
        land_b = _place_in_zone(
            engine,
            object_id="b-land-1",
            ref="obj-b-land-1",
            oracle_id=_PLAINS_ORACLE_ID,
            name="Plains",
            owner="B",
            zone="library",
            position="top",
        )
        creat_b = _place_in_zone(
            engine,
            object_id="b-creat-1",
            ref="obj-b-creat-1",
            oracle_id=_GRIZZLY_BEARS_ORACLE_ID,
            name="Grizzly Bears",
            owner="B",
            zone="library",
            position="top",
        )

        # Non-Zombie combat damage is NOT replaced.
        not_replaced = replace_zombie_combat_damage_with_mill(
            engine,
            source_card=non_zombie,
            damaged_player="B",
            amount=2,
            is_combat=True,
            target_kind="player",
        )
        self.assertFalse(not_replaced["replaced"])

        # Zombie non-combat damage is NOT replaced.
        non_combat = replace_zombie_combat_damage_with_mill(
            engine,
            source_card=zombie,
            damaged_player="B",
            amount=2,
            is_combat=False,
            target_kind="player",
        )
        self.assertFalse(non_combat["replaced"])

        # Zombie combat damage to a player IS replaced with mill of 2 cards.
        life_before = engine.state.players["B"].life
        replaced = replace_zombie_combat_damage_with_mill(
            engine,
            source_card=zombie,
            damaged_player="B",
            amount=2,
            is_combat=True,
            target_kind="player",
        )
        self.assertTrue(replaced["replaced"])
        self.assertEqual(replaced["prevented_damage"], 2)
        self.assertEqual(replaced["milled_count"], 2)
        self.assertEqual(engine.state.players["B"].life, life_before)
        self.assertEqual(creat_b.zone, "graveyard")
        self.assertEqual(land_b.zone, "graveyard")
        self.assertTrue(
            any(ev.code == UNDEAD_ALCHEMIST_COMBAT_MILL_EVENT for ev in engine.state.events)
        )
        # Exactly 1 trigger queued (for the creature card, NOT the land).
        self.assertEqual(len(replaced["queued_triggers"]), 1)
        trig = replaced["queued_triggers"][0]
        self.assertIsNone(trig.card_object_id)

        # Resolve the trigger via choice handler + executor.
        handler = default_semantic_choice_registry().handler_for_operation(
            UNDEAD_ALCHEMIST_EXILE_ZOMBIE_OP
        )
        prep = handler.prepare(
            trig.context["effects"][0],
            _fake_choice_context("A", stack_ref=trig.ref),
        )
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], UndeadAlchemistExileZombieIntent)

        actor, res = execute_p2_b4_10_intent(engine, prep.preparation_intents[0])
        self.assertEqual(actor, "A")
        self.assertTrue(res["exiled"])
        self.assertEqual(creat_b.zone, "exile")
        self.assertEqual(land_b.zone, "graveyard")
        self.assertEqual(len(res["token_refs"]), 1)
        self.assertTrue(
            any(ev.code == UNDEAD_ALCHEMIST_EXILE_ZOMBIE_EVENT for ev in engine.state.events)
        )

        # Verify controller's own creature milled from A's library does NOT trigger A's Alchemist.
        own_creat = _place_in_zone(
            engine,
            object_id="a-creat-1",
            ref="obj-a-creat-1",
            oracle_id=_GRIZZLY_BEARS_ORACLE_ID,
            name="Grizzly Bears",
            owner="A",
            zone="graveyard",
        )
        self.assertEqual(
            queue_undead_alchemist_triggers_for_card(
                engine, card=own_creat, owner="A", from_zone="library"
            ),
            [],
        )
        # Non-library source does NOT trigger Alchemist.
        opp_creat_hand = _place_in_zone(
            engine,
            object_id="b-creat-2",
            ref="obj-b-creat-2",
            oracle_id=_CRAW_WURM_ORACLE_ID,
            name="Craw Wurm",
            owner="B",
            zone="graveyard",
        )
        self.assertEqual(
            queue_undead_alchemist_triggers_for_card(
                engine, card=opp_creat_hand, owner="B", from_zone="hand"
            ),
            [],
        )
        # CR 608.2c: if the milled creature card already left the graveyard, still create token.
        token_intent = UndeadAlchemistExileZombieIntent(
            actor="A",
            source_object_id=alchemist.object_id,
            source_ref=alchemist.ref,
            stack_ref="st-gone",
            card_object_id="nonexistent-oid",
            card_ref="nonexistent-ref",
            card_owner="B",
        )
        _, gone_res = execute_p2_b4_10_intent(engine, token_intent)
        self.assertFalse(gone_res["exiled"])
        self.assertEqual(len(gone_res["token_refs"]), 1)


if __name__ == "__main__":
    unittest.main()
