"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-94`` (``p2-b3-34``).

Covers 2 cards:
1. Necron Overlord (``2c0de95f-4269-439c-a1bc-faa11348b185``)
   - ``Relentless March — {X}, {T}, Tap X untapped artifacts you control:
     Target opponent loses X life.``
2. Nexos (``4b9a2d17-205a-49cf-98c3-fd833015da18``)
   - ``Strategic Coordinator — Basic lands you control have "{T}: Add {C}{C}.
     Spend this mana only on costs that contain {X}."``
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.mana_provenance import mana_provenance_lots
from quorune.model import CardInstance, GameConfig
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_static_control_10_runtime import (
    NECRON_OVERLORD_ACTIVATED_EVENT,
    NECRON_OVERLORD_HANDLER_ID,
    NECRON_OVERLORD_NAME,
    NECRON_OVERLORD_OP,
    NECRON_OVERLORD_ORACLE_ID,
    NECRON_OVERLORD_RESOLVED_EVENT,
    NEXOS_MANA_ACTIVATED_EVENT,
    NEXOS_MANA_RESTRICTION,
    NEXOS_NAME,
    NEXOS_OP,
    NEXOS_ORACLE_ID,
    P2_B3_34_INTENT_TYPES,
    P2_B3_34_OPS,
    NecronOverlordIntent,
    activate_necron_overlord_ability,
    activate_nexos_basic_land_mana_ability,
    bind_p2_b3_34_effect,
    can_spend_nexos_mana_on_cost,
    eligible_nexos_basic_lands,
    execute_p2_b3_34_intent,
    granted_abilities_for_land,
    legal_necron_overlord_artifact_candidates,
    nexos_is_active_for_controller,
)

_ROOT = Path(__file__).resolve().parents[1]
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_34.json"


def _make_engine(seed: int = 94) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    deck_a = DeckDefinition(
        name="SeatA",
        commanders=("Isamaru, Hound of Konda",),
        entries=(
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Forest", 20, "mainboard"),
            DeckEntry("Swamp", 20, "mainboard"),
        ),
    )
    deck_b = DeckDefinition(
        name="SeatB",
        commanders=("Isamaru, Hound of Konda",),
        entries=(
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 20, "mainboard"),
            DeckEntry("Island", 20, "mainboard"),
        ),
    )
    deck_c = DeckDefinition(
        name="SeatC",
        commanders=("Isamaru, Hound of Konda",),
        entries=(
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Mountain", 20, "mainboard"),
            DeckEntry("Forest", 20, "mainboard"),
        ),
    )
    return CommanderEngine.create(
        db,
        {"P1": deck_a, "P2": deck_b, "P3": deck_c},
        first_player="P1",
        config=GameConfig(seed=seed),
    )


def _put_on_battlefield(
    engine: CommanderEngine,
    seat: str,
    object_id: str,
    name: str,
    type_line: str,
    oracle_id: str = "",
    *,
    tapped: bool = False,
    summoning_sick: bool = False,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=f"ref:{object_id}",
        oracle_id=oracle_id or f"oracle:{name.lower().replace(' ', '-')}",
        printed_name=name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        tapped=tapped,
        entered_battlefield_turn_sequence=(
            int(getattr(engine.state, "turn_sequence", 1) or 1) if summoning_sick else 0
        ),
        annotations={
            "type_line": type_line,
            **({"summoning_sick": True} if summoning_sick else {}),
        },
    )
    engine.state.cards[object_id] = card
    engine.state.players[seat].zones["battlefield"].append(object_id)
    return card


class P2Sb94WireAndRegistryTests(unittest.TestCase):
    def test_wire_spec_and_choice_registry_registration_p2_sb_94(self) -> None:
        raw = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        handler_names = [h["card_name"] for h in raw["handlers"]]
        self.assertEqual(handler_names, [NECRON_OVERLORD_NAME, NEXOS_NAME])

        loaded_face_names = {
            name for h in load_p2_wire_spec_handlers() for name in h.face_names
        }
        self.assertIn(NECRON_OVERLORD_NAME, loaded_face_names)
        self.assertIn(NEXOS_NAME, loaded_face_names)

        db = CardDatabase(resolve_pinned_card_db())
        self.assertEqual(db.lookup(NECRON_OVERLORD_NAME).oracle_id, NECRON_OVERLORD_ORACLE_ID)
        self.assertEqual(db.lookup(NEXOS_NAME).oracle_id, NEXOS_ORACLE_ID)

        self.assertIn(NECRON_OVERLORD_OP, P2_B3_34_OPS)
        self.assertIn(NEXOS_OP, P2_B3_34_OPS)
        for cls in P2_B3_34_INTENT_TYPES:
            self.assertIn(cls, CREATION_INTENT_TYPES)

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(NECRON_OVERLORD_OP)
        self.assertEqual(handler.handler_id, NECRON_OVERLORD_HANDLER_ID)


class P2Sb94NecronOverlordTests(unittest.TestCase):
    def test_necron_overlord_activate_and_resolve_x_2_p2_sb_94(self) -> None:
        engine = _make_engine(seed=9401)
        overlord = _put_on_battlefield(
            engine,
            "P1",
            "obj:overlord",
            NECRON_OVERLORD_NAME,
            "Artifact Creature — Necron Noble",
            NECRON_OVERLORD_ORACLE_ID,
        )
        art1 = _put_on_battlefield(engine, "P1", "obj:art1", "Sol Ring", "Artifact")
        art2 = _put_on_battlefield(engine, "P1", "obj:art2", "Arcane Signet", "Artifact")
        _put_on_battlefield(engine, "P1", "obj:tapped", "Mox Amber", "Artifact", tapped=True)

        candidates = legal_necron_overlord_artifact_candidates(engine, "P1", overlord.object_id)
        self.assertEqual({c.object_id for c in candidates}, {art1.object_id, art2.object_id})

        engine.state.players["P1"].mana_pool["B"] = 2
        life_before = engine.state.players["P2"].life

        item = activate_necron_overlord_ability(
            engine,
            "P1",
            overlord.object_id,
            2,
            [art1.object_id, art2.object_id],
            "P2",
        )
        self.assertTrue(overlord.tapped)
        self.assertTrue(art1.tapped)
        self.assertTrue(art2.tapped)
        self.assertEqual(engine.state.players["P1"].mana_pool["B"], 0)

        raw_effect = item.context["effects"][0]
        intent = bind_p2_b3_34_effect(engine, item, raw_effect)
        self.assertIsInstance(intent, NecronOverlordIntent)
        actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "P1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["life_lost"], 2)
        self.assertEqual(engine.state.players["P2"].life, life_before - 2)

        codes = [e.code for e in engine.state.events]
        self.assertIn(NECRON_OVERLORD_ACTIVATED_EVENT, codes)
        self.assertIn(NECRON_OVERLORD_RESOLVED_EVENT, codes)

    def test_necron_overlord_x_zero_allowed_p2_sb_94(self) -> None:
        engine = _make_engine(seed=9402)
        overlord = _put_on_battlefield(
            engine,
            "P1",
            "obj:overlord",
            NECRON_OVERLORD_NAME,
            "Artifact Creature — Necron Noble",
            NECRON_OVERLORD_ORACLE_ID,
        )
        life_before = engine.state.players["P3"].life
        item = activate_necron_overlord_ability(
            engine,
            "P1",
            overlord.object_id,
            0,
            [],
            "P3",
        )
        intent = bind_p2_b3_34_effect(engine, item, item.context["effects"][0])
        _, details = execute_p2_b3_34_intent(engine, intent)
        self.assertTrue(overlord.tapped)
        self.assertEqual(details["life_lost"], 0)
        self.assertEqual(engine.state.players["P3"].life, life_before)

    def test_necron_overlord_rejects_self_tap_and_illegal_costs_p2_sb_94(self) -> None:
        engine = _make_engine(seed=9403)
        overlord = _put_on_battlefield(
            engine,
            "P1",
            "obj:overlord",
            NECRON_OVERLORD_NAME,
            "Artifact Creature — Necron Noble",
            NECRON_OVERLORD_ORACLE_ID,
        )
        engine.state.players["P1"].mana_pool["C"] = 2

        with self.assertRaises(SemanticNodeError):
            activate_necron_overlord_ability(
                engine,
                "P1",
                overlord.object_id,
                1,
                [overlord.object_id],
                "P2",
            )

        with self.assertRaises(SemanticNodeError):
            activate_necron_overlord_ability(
                engine,
                "P1",
                overlord.object_id,
                0,
                [],
                "P1",
            )

        sick = _put_on_battlefield(
            engine,
            "P1",
            "obj:sick",
            NECRON_OVERLORD_NAME,
            "Artifact Creature — Necron Noble",
            NECRON_OVERLORD_ORACLE_ID,
            summoning_sick=True,
        )
        with self.assertRaises(SemanticNodeError):
            activate_necron_overlord_ability(
                engine,
                "P1",
                sick.object_id,
                0,
                [],
                "P2",
            )

    def test_necron_overlord_fizzles_when_target_eliminated_p2_sb_94(self) -> None:
        engine = _make_engine(seed=9404)
        overlord = _put_on_battlefield(
            engine,
            "P1",
            "obj:overlord",
            NECRON_OVERLORD_NAME,
            "Artifact Creature — Necron Noble",
            NECRON_OVERLORD_ORACLE_ID,
        )
        art1 = _put_on_battlefield(engine, "P1", "obj:art1", "Sol Ring", "Artifact")
        engine.state.players["P1"].mana_pool["C"] = 1
        item = activate_necron_overlord_ability(
            engine,
            "P1",
            overlord.object_id,
            1,
            [art1.object_id],
            "P2",
        )
        engine.state.players["P2"].in_game = False
        life_before = engine.state.players["P2"].life

        intent = bind_p2_b3_34_effect(engine, item, item.context["effects"][0])
        _, details = execute_p2_b3_34_intent(engine, intent)
        self.assertTrue(details["fizzled"])
        self.assertEqual(details["life_lost"], 0)
        self.assertEqual(engine.state.players["P2"].life, life_before)


class P2Sb94NexosTests(unittest.TestCase):
    def test_nexos_grants_x_only_mana_ability_to_basic_lands_only_p2_sb_94(self) -> None:
        engine = _make_engine(seed=9405)
        nexos = _put_on_battlefield(
            engine,
            "P1",
            "obj:nexos",
            NEXOS_NAME,
            "Creature — Human Tyranid Advisor",
            NEXOS_ORACLE_ID,
        )
        forest = _put_on_battlefield(engine, "P1", "obj:forest", "Forest", "Basic Land — Forest")
        nonbasic = _put_on_battlefield(
            engine, "P1", "obj:nonbasic", "Command Tower", "Land"
        )
        opp_plains = _put_on_battlefield(
            engine, "P2", "obj:opp_plains", "Plains", "Basic Land — Plains"
        )

        self.assertTrue(nexos_is_active_for_controller(engine, "P1"))
        self.assertFalse(nexos_is_active_for_controller(engine, "P2"))

        eligible = eligible_nexos_basic_lands(engine, "P1")
        self.assertEqual([c.object_id for c in eligible], [forest.object_id])
        self.assertEqual(len(granted_abilities_for_land(engine, forest)), 1)
        self.assertEqual(granted_abilities_for_land(engine, nonbasic), [])
        self.assertEqual(granted_abilities_for_land(engine, opp_plains), [])

        res = activate_nexos_basic_land_mana_ability(engine, "P1", forest.object_id)
        self.assertTrue(forest.tapped)
        self.assertEqual(res["mana_added"], {"C": 2})
        self.assertEqual(res["restriction"], NEXOS_MANA_RESTRICTION)
        self.assertEqual(engine.state.players["P1"].mana_pool["C"], 2)

        lots = mana_provenance_lots(engine.state.players["P1"])
        self.assertEqual(len(lots), 1)
        self.assertEqual(lots[0].restriction, NEXOS_MANA_RESTRICTION)
        self.assertEqual(lots[0].bundle, (("C", 2),))

        self.assertTrue(can_spend_nexos_mana_on_cost(cost_contains_x=True))
        self.assertFalse(can_spend_nexos_mana_on_cost(cost_contains_x=False))

        with self.assertRaises(SemanticNodeError):
            activate_nexos_basic_land_mana_ability(engine, "P1", nonbasic.object_id)

        nexos.phased_out = True
        self.assertFalse(nexos_is_active_for_controller(engine, "P1"))
        self.assertEqual(granted_abilities_for_land(engine, forest), [])

        codes = [e.code for e in engine.state.events]
        self.assertIn(NEXOS_MANA_ACTIVATED_EVENT, codes)

    def test_nexos_mana_pays_for_necron_overlord_x_cost_p2_sb_94(self) -> None:
        engine = _make_engine(seed=9406)
        _put_on_battlefield(
            engine,
            "P1",
            "obj:nexos",
            NEXOS_NAME,
            "Creature — Human Tyranid Advisor",
            NEXOS_ORACLE_ID,
        )
        forest = _put_on_battlefield(engine, "P1", "obj:forest", "Forest", "Basic Land — Forest")
        overlord = _put_on_battlefield(
            engine,
            "P1",
            "obj:overlord",
            NECRON_OVERLORD_NAME,
            "Artifact Creature — Necron Noble",
            NECRON_OVERLORD_ORACLE_ID,
        )
        art1 = _put_on_battlefield(engine, "P1", "obj:art1", "Sol Ring", "Artifact")
        art2 = _put_on_battlefield(engine, "P1", "obj:art2", "Arcane Signet", "Artifact")

        activate_nexos_basic_land_mana_ability(engine, "P1", forest.object_id)
        life_before = engine.state.players["P2"].life

        item = activate_necron_overlord_ability(
            engine,
            "P1",
            overlord.object_id,
            2,
            [art1.object_id, art2.object_id],
            "P2",
        )
        self.assertEqual(engine.state.players["P1"].mana_pool["C"], 0)
        self.assertEqual(list(mana_provenance_lots(engine.state.players["P1"])), [])

        intent = bind_p2_b3_34_effect(engine, item, item.context["effects"][0])
        _, details = execute_creation_intent(engine, intent)
        self.assertEqual(details["life_lost"], 2)
        self.assertEqual(engine.state.players["P2"].life, life_before - 2)


if __name__ == "__main__":
    unittest.main()
