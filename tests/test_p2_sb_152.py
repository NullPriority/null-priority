"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-152`` (``p2-b4-32``).

Covers 2 cards:
1. Bounty of the Luxa (``e6b20c30-88c2-4cb0-a5e4-46f1df924a7c``)
   - ``At the beginning of your first main phase, remove all flood counters from
     this enchantment. If no counters were removed this way, put a flood counter
     on this enchantment and draw a card. Otherwise, add {C}{G}{U}.``
2. From Under the Floorboards (``a1fc4269-f3e4-4a59-849d-aa1727eef23a``)
   - ``Madness {X}{B}{B}``
   - ``Create three tapped 2/2 black Zombie creature tokens and you gain 3 life.
     If this spell's madness cost was paid, instead create X of those tokens and
     you gain X life.``
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import ScalarChoice, SemanticChoiceError
from quorune.semantic_choices.p2_b4_32_choices import (
    BountyOfTheLuxaTriggerChoiceHandler,
    FromUnderTheFloorboardsMadnessChoiceHandler,
    FromUnderTheFloorboardsResolveChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_b4_32_runtime import (
    BOUNTY_FLOOD_COUNTER,
    BOUNTY_OF_THE_LUXA_CAPABILITY,
    BOUNTY_OF_THE_LUXA_EVENT,
    BOUNTY_OF_THE_LUXA_HANDLER_ID,
    BOUNTY_OF_THE_LUXA_NAME,
    BOUNTY_OF_THE_LUXA_OP,
    BOUNTY_OF_THE_LUXA_ORACLE_ID,
    BOUNTY_OF_THE_LUXA_STATS_KEY,
    BOUNTY_OF_THE_LUXA_TEMPLATE_ID,
    FLOORBOARDS_MADNESS_CAPABILITY,
    FLOORBOARDS_MADNESS_CAST_EVENT,
    FLOORBOARDS_MADNESS_DECLINED_EVENT,
    FLOORBOARDS_MADNESS_HANDLER_ID,
    FLOORBOARDS_MADNESS_OP,
    FLOORBOARDS_MADNESS_STATS_KEY,
    FLOORBOARDS_MADNESS_TEMPLATE_ID,
    FLOORBOARDS_NAME,
    FLOORBOARDS_ORACLE_ID,
    FLOORBOARDS_RESOLVE_CAPABILITY,
    FLOORBOARDS_RESOLVE_HANDLER_ID,
    FLOORBOARDS_RESOLVE_OP,
    FLOORBOARDS_RESOLVED_STATS_KEY,
    FLOORBOARDS_RESOLVE_TEMPLATE_ID,
    FLOORBOARDS_RESOLVED_EVENT,
    P2_B4_32_INTENT_TYPES,
    P2_B4_32_OPS,
    BountyOfTheLuxaTriggerIntent,
    FromUnderTheFloorboardsMadnessIntent,
    FromUnderTheFloorboardsResolveIntent,
    bind_p2_b4_32_effect,
    execute_p2_b4_32_intent,
    flood_counter_count,
    floorboards_madness_rider,
)


def _make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


class TestP2Sb152(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self) -> CommanderEngine:
        d1 = _make_deck(
            "P1",
            "Tasigur, the Golden Fang",
            [
                (BOUNTY_OF_THE_LUXA_NAME, 1),
                (FLOORBOARDS_NAME, 1),
                ("Forest", 49),
                ("Island", 48),
            ],
        )
        d2 = _make_deck(
            "P2",
            "Talrand, Sky Summoner",
            [("Island", 99)],
        )
        return CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2},
            first_player="p1",
            config=GameConfig(seed=152),
        )

    def _put_card(
        self,
        engine: CommanderEngine,
        *,
        owner: str,
        ref: str,
        object_id: str,
        oracle_id: str,
        printed_name: str,
        zone: str,
        type_line: str,
    ) -> CardInstance:
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=printed_name,
            marked_damage=0,
            annotations={"type_line": type_line},
            zone=zone,
            owner=owner,
            controller=owner,
        )
        engine.state.cards[object_id] = card
        engine.state.players[owner].zones.setdefault(zone, []).append(object_id)
        return card

    def test_wire_spec_and_registry_registration_p2_sb_152(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_32.json"
        )
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in raw["handlers"]}
        self.assertEqual(
            handler_ids,
            {
                "p2-b4-32-bounty-of-the-luxa",
                "p2-b4-32-from-under-the-floorboards",
            },
        )
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        all_handlers = load_p2_wire_spec_handlers()
        loaded_ids = {h.handler_id for h in all_handlers}
        self.assertTrue(handler_ids.issubset(loaded_ids))

        registry = default_semantic_choice_registry()
        for op in P2_B4_32_OPS:
            self.assertIsNotNone(registry.handler_for(op))
        for intent_cls in P2_B4_32_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        self.assertEqual(
            registry.handler_for(BOUNTY_OF_THE_LUXA_OP).handler_id,
            BOUNTY_OF_THE_LUXA_HANDLER_ID,
        )
        self.assertEqual(
            registry.handler_for(FLOORBOARDS_MADNESS_OP).handler_id,
            FLOORBOARDS_MADNESS_HANDLER_ID,
        )
        self.assertEqual(
            registry.handler_for(FLOORBOARDS_RESOLVE_OP).handler_id,
            FLOORBOARDS_RESOLVE_HANDLER_ID,
        )

    def test_oracle_ir_compilation_matches_exact_nodes_p2_sb_152(self) -> None:
        bounty = self.db.get(BOUNTY_OF_THE_LUXA_NAME)
        self.assertEqual(bounty.oracle_id, BOUNTY_OF_THE_LUXA_ORACLE_ID)
        bounty_ir = compile_oracle_card(bounty)
        self.assertTrue(bounty_ir.fully_lowerable)
        self.assertEqual(len(bounty_ir.nodes), 1)
        self.assertEqual(bounty_ir.nodes[0].template_id, BOUNTY_OF_THE_LUXA_TEMPLATE_ID)
        self.assertIn(BOUNTY_OF_THE_LUXA_CAPABILITY, bounty_ir.nodes[0].capability_deps)

        floorboards = self.db.get(FLOORBOARDS_NAME)
        self.assertEqual(floorboards.oracle_id, FLOORBOARDS_ORACLE_ID)
        fb_ir = compile_oracle_card(floorboards)
        self.assertTrue(fb_ir.fully_lowerable)
        self.assertEqual(len(fb_ir.nodes), 2)
        self.assertEqual(fb_ir.nodes[0].template_id, FLOORBOARDS_MADNESS_TEMPLATE_ID)
        self.assertEqual(fb_ir.nodes[1].template_id, FLOORBOARDS_RESOLVE_TEMPLATE_ID)
        self.assertIn(FLOORBOARDS_MADNESS_CAPABILITY, fb_ir.nodes[0].capability_deps)
        self.assertIn(FLOORBOARDS_RESOLVE_CAPABILITY, fb_ir.nodes[1].capability_deps)

    def test_bounty_of_the_luxa_alternating_flood_draw_and_mana_p2_sb_152(self) -> None:
        engine = self._create_engine()
        bounty = self._put_card(
            engine,
            owner="p1",
            ref="luxa_bf_1",
            object_id="luxa_obj_1",
            oracle_id=BOUNTY_OF_THE_LUXA_ORACLE_ID,
            printed_name=BOUNTY_OF_THE_LUXA_NAME,
            zone="battlefield",
            type_line="Enchantment",
        )
        p1 = engine.state.players["p1"]
        hand_before = len(p1.zones["hand"])
        c_before = p1.mana_pool.get("C", 0)
        g_before = p1.mana_pool.get("G", 0)
        u_before = p1.mana_pool.get("U", 0)

        # Turn 1: 0 flood counters -> put 1 flood counter and draw a card
        handler = BountyOfTheLuxaTriggerChoiceHandler()
        prep = handler.prepare(
            {
                "op": BOUNTY_OF_THE_LUXA_OP,
                "p2_b4_32_version": 1,
                "_actor": "p1",
                "_source_ref": bounty.ref,
            },
            SimpleNamespace(state=engine.state, actor="p1"),
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        actor1, det1 = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(actor1, "p1")
        self.assertEqual(det1["branch"], "put_flood_and_draw")
        self.assertEqual(det1["removed_flood_counters"], 0)
        self.assertEqual(flood_counter_count(engine, bounty.ref), 1)
        self.assertEqual(len(p1.zones["hand"]), hand_before + 1)

        # Simulate extra proliferated flood counter: ALL are removed and {C}{G}{U} added once
        bounty.counters[BOUNTY_FLOOD_COUNTER] = 3
        intent2 = BountyOfTheLuxaTriggerIntent(actor="p1", source_ref=bounty.ref)
        actor2, det2 = execute_p2_b4_32_intent(engine, intent2)
        self.assertEqual(actor2, "p1")
        self.assertEqual(det2["branch"], "add_cgu")
        self.assertEqual(det2["removed_flood_counters"], 3)
        self.assertEqual(flood_counter_count(engine, bounty.ref), 0)
        self.assertEqual(p1.mana_pool.get("C", 0), c_before + 1)
        self.assertEqual(p1.mana_pool.get("G", 0), g_before + 1)
        self.assertEqual(p1.mana_pool.get("U", 0), u_before + 1)

        self.assertEqual(len(p1.stats[BOUNTY_OF_THE_LUXA_STATS_KEY]), 2)
        codes = [ev.code for ev in engine.state.events]
        self.assertIn(BOUNTY_OF_THE_LUXA_EVENT, codes)

    def test_floorboards_normal_cast_creates_three_tapped_zombies_and_gains_three_life_p2_sb_152(self) -> None:
        engine = self._create_engine()
        p1 = engine.state.players["p1"]
        life_before = p1.life
        bf_before = len(p1.zones["battlefield"])

        handler = FromUnderTheFloorboardsResolveChoiceHandler()
        prep = handler.prepare(
            {
                "op": FLOORBOARDS_RESOLVE_OP,
                "p2_b4_32_version": 1,
                "_actor": "p1",
                "_source_ref": "fb_src_normal",
            },
            SimpleNamespace(state=engine.state, actor="p1"),
        )
        self.assertIsNone(prep.request)
        actor, details = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["madness_paid"])
        self.assertEqual(details["tokens_created"], 3)
        self.assertEqual(details["life_gained"], 3)
        self.assertEqual(p1.life, life_before + 3)
        self.assertEqual(len(p1.zones["battlefield"]), bf_before + 3)

        for ref in details["token_refs"]:
            tok = next(c for c in engine.state.cards.values() if c.ref == ref)
            self.assertEqual(tok.printed_name, "Zombie")
            self.assertEqual(tok.controller, "p1")
            self.assertEqual(tok.zone, "battlefield")
            self.assertTrue(tok.annotations["tapped"])
            self.assertTrue(tok.annotations["is_token"])
            self.assertEqual(tok.annotations["colors"], ["B"])
            self.assertEqual(tok.annotations["power"], "2")
            self.assertEqual(tok.annotations["toughness"], "2")

        self.assertEqual(len(p1.stats[FLOORBOARDS_RESOLVED_STATS_KEY]), 1)
        self.assertIn(FLOORBOARDS_RESOLVED_EVENT, [ev.code for ev in engine.state.events])

    def test_floorboards_madness_cast_x_and_decline_paths_p2_sb_152(self) -> None:
        engine = self._create_engine()
        p1 = engine.state.players["p1"]
        fb_card = self._put_card(
            engine,
            owner="p1",
            ref="fb_card_1",
            object_id="fb_obj_1",
            oracle_id=FLOORBOARDS_ORACLE_ID,
            printed_name=FLOORBOARDS_NAME,
            zone="hand",
            type_line="Sorcery",
        )

        # Prompt choice verification
        madness_handler = FromUnderTheFloorboardsMadnessChoiceHandler()
        ctx = SimpleNamespace(state=engine.state, actor="p1")
        prep = madness_handler.prepare(
            {
                "op": FLOORBOARDS_MADNESS_OP,
                "p2_b4_32_version": 1,
                "_actor": "p1",
                "_source_ref": fb_card.ref,
            },
            ctx,
        )
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)

        # Choose madness cast with X=5
        comp = madness_handler.complete(
            prep.continuation_effect,
            {"decision": "cast_madness", "x_value": 5},
            ctx,
        )
        actor, m_det = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(m_det["madness_paid"])
        self.assertEqual(m_det["x_value"], 5)
        self.assertEqual(fb_card.zone, "exile")
        self.assertIsNotNone(floorboards_madness_rider(engine, fb_card.ref))
        self.assertEqual(len(p1.stats[FLOORBOARDS_MADNESS_STATS_KEY]), 1)
        self.assertIn(FLOORBOARDS_MADNESS_CAST_EVENT, [ev.code for ev in engine.state.events])

        # Resolve picks up the CR 400.7-matched rider (X=5)
        life_before = p1.life
        bf_before = len(p1.zones["battlefield"])
        _, r_det = execute_p2_b4_32_intent(
            engine,
            FromUnderTheFloorboardsResolveIntent(actor="p1", source_ref=fb_card.ref),
        )
        self.assertTrue(r_det["madness_paid"])
        self.assertEqual(r_det["tokens_created"], 5)
        self.assertEqual(r_det["life_gained"], 5)
        self.assertEqual(p1.life, life_before + 5)
        self.assertEqual(len(p1.zones["battlefield"]), bf_before + 5)

        # Decline path moves a discarded copy to graveyard
        fb_card_2 = self._put_card(
            engine,
            owner="p1",
            ref="fb_card_2",
            object_id="fb_obj_2",
            oracle_id=FLOORBOARDS_ORACLE_ID,
            printed_name=FLOORBOARDS_NAME,
            zone="hand",
            type_line="Sorcery",
        )
        _, d_det = execute_p2_b4_32_intent(
            engine,
            FromUnderTheFloorboardsMadnessIntent(
                actor="p1",
                source_ref=fb_card_2.ref,
                decision="decline",
                x_value=0,
            ),
        )
        self.assertFalse(d_det["madness_paid"])
        self.assertEqual(fb_card_2.zone, "graveyard")
        self.assertIn(FLOORBOARDS_MADNESS_DECLINED_EVENT, [ev.code for ev in engine.state.events])

    def test_binder_and_version_guard_p2_sb_152(self) -> None:
        item = SimpleNamespace(
            controller="p1",
            source_object_id="src_1",
            ref="stk_1",
            context={"madness_paid": True, "x_value": 4},
        )
        bound = bind_p2_b4_32_effect(
            None,
            item,
            {"op": FLOORBOARDS_RESOLVE_OP, "p2_b4_32_version": 1},
        )
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "src_1")
        self.assertTrue(bound["madness_paid"])
        self.assertEqual(bound["x_value"], 4)

        self.assertIsNone(bind_p2_b4_32_effect(None, item, {"op": "unrelated_op"}))

        with self.assertRaises(SemanticNodeError):
            bind_p2_b4_32_effect(
                None,
                item,
                {"op": BOUNTY_OF_THE_LUXA_OP, "p2_b4_32_version": 99},
            )
        with self.assertRaises(SemanticChoiceError):
            BountyOfTheLuxaTriggerChoiceHandler().prepare(
                {"op": BOUNTY_OF_THE_LUXA_OP, "p2_b4_32_version": 99},
                SimpleNamespace(actor="p1"),
            )


if __name__ == "__main__":
    unittest.main()
