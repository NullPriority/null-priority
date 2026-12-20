"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-117`` (``p2-b3-57``).

Covers 2 cards:
1. Mogg Assassin (``36a6925a-621e-47d6-8cb3-1b2886e1986e``)
   - ``{T}: You choose target creature an opponent controls, and that opponent
     chooses target creature. Flip a coin. If you win the flip, destroy the
     creature you chose. If you lose the flip, destroy the creature your
     opponent chose.``
2. Planar Chaos (``f0864dbb-4d91-4282-a774-7b225e649ca8``)
   - ``At the beginning of your upkeep, flip a coin. If you lose the flip,
     sacrifice this enchantment.``
   - ``Whenever a player casts a spell, that player flips a coin. If they lose
     the flip, counter that spell.``
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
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
    ObjectChoice,
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from quorune.semantic_runtime.static_control_mogg_planar_runtime import (
    MOGG_ASSASSIN_CAPABILITY,
    MOGG_ASSASSIN_EVENT,
    MOGG_ASSASSIN_NAME,
    MOGG_ASSASSIN_OP,
    MOGG_ASSASSIN_ORACLE_ID,
    P2_B3_57_OPS,
    PLANAR_CHAOS_CAST_CAPABILITY,
    PLANAR_CHAOS_CAST_EVENT,
    PLANAR_CHAOS_CAST_OP,
    PLANAR_CHAOS_NAME,
    PLANAR_CHAOS_ORACLE_ID,
    PLANAR_CHAOS_UPKEEP_CAPABILITY,
    PLANAR_CHAOS_UPKEEP_EVENT,
    PLANAR_CHAOS_UPKEEP_OP,
    MoggAssassinIntent,
    PlanarChaosCastIntent,
    PlanarChaosUpkeepIntent,
    bind_p2_b3_57_effect,
    execute_p2_b3_57_intent,
)
from quorune.semantic_runtime.context import SemanticNodeError

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_57.json"
_TARGET_ORACLE_IDS = (MOGG_ASSASSIN_ORACLE_ID, PLANAR_CHAOS_ORACLE_ID)


def _cloned_registry_with_sb117_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (
        MOGG_ASSASSIN_CAPABILITY,
        PLANAR_CHAOS_UPKEEP_CAPABILITY,
        PLANAR_CHAOS_CAST_CAPABILITY,
    ):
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
    seed: int = 11701,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB117 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ("Isamaru, Hound of Konda",),
    )
    decks = {seat: deck for seat in seats}
    return CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
    )


def _add_card(
    engine: CommanderEngine,
    *,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Goblin Assassin",
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann = dict(annotations or {})
    ann.setdefault("type_line", type_line)
    card = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        annotations=ann,
    )
    engine.state.cards[card.object_id] = card
    if zone in ("battlefield", "graveyard", "hand", "library", "exile"):
        engine.state.players[ctrl].zones.setdefault(zone, []).append(card.object_id)
    return card


class TestP2Sb117(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_117(self) -> None:
        raw = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        handler_names = set()
        for h in raw["handlers"]:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)
            handler_names.add(h["card_name"])
        self.assertEqual(handler_names, {MOGG_ASSASSIN_NAME, PLANAR_CHAOS_NAME})

        loaded = load_p2_wire_spec_handlers()
        loaded_faces = {fn for h in loaded for fn in h.face_names}
        self.assertIn(MOGG_ASSASSIN_NAME, loaded_faces)
        self.assertIn(PLANAR_CHAOS_NAME, loaded_faces)

        registry = default_semantic_choice_registry()
        for op in P2_B3_57_OPS:
            self.assertIsNotNone(registry.handler_for_operation(op))

        trusted_reg = _cloned_registry_with_sb117_trusted()
        for cap_id in (
            MOGG_ASSASSIN_CAPABILITY,
            PLANAR_CHAOS_UPKEEP_CAPABILITY,
            PLANAR_CHAOS_CAST_CAPABILITY,
        ):
            self.assertEqual(trusted_reg.capability(cap_id)["status"], "trusted")

        for oid in _TARGET_ORACLE_IDS:
            rec = self.db.by_oracle_id(oid)
            self.assertIsNotNone(rec)

    def test_mogg_assassin_two_step_choice_and_win_lose_p2_sb_117(self) -> None:
        engine = _build_engine(self.db)
        mogg = _add_card(
            engine,
            ref="mogg_1",
            oracle_id=MOGG_ASSASSIN_ORACLE_ID,
            printed_name=MOGG_ASSASSIN_NAME,
            owner="A",
            type_line="Creature — Goblin Assassin",
        )
        opp_creature = _add_card(
            engine,
            ref="opp_bear_1",
            oracle_id=MOGG_ASSASSIN_ORACLE_ID,
            printed_name="Opponent Bear",
            owner="B",
            type_line="Creature — Bear",
        )
        my_creature = _add_card(
            engine,
            ref="my_elf_1",
            oracle_id=MOGG_ASSASSIN_ORACLE_ID,
            printed_name="My Elf",
            owner="A",
            type_line="Creature — Elf",
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MOGG_ASSASSIN_OP)
        base_effect = {
            "op": MOGG_ASSASSIN_OP,
            "p2_b3_57_version": 1,
            "_actor": "A",
            "_source_ref": mogg.ref,
            "_stack_ref": "stk_mogg_1",
            "won_override": True,
        }

        # Step 1: Controller A chooses opponent's creature
        prep1 = handler.prepare(base_effect, engine)
        self.assertIsNotNone(prep1.request)
        self.assertIsInstance(prep1.request.choice, ObjectChoice)
        self.assertEqual(prep1.request.public_context["actor"], "A")
        self.assertEqual(prep1.request.choice.legal_refs, (opp_creature.ref,))

        comp1 = handler.complete(
            SimpleNamespace(effect=prep1.continuation_effect),
            {"controller_target_ref": [opp_creature.ref]},
            engine,
        )
        self.assertEqual(len(comp1.prepend_effects), 1)
        self.assertEqual(comp1.intents, ())

        # Step 2: Opponent B chooses any creature on battlefield
        prep2 = handler.prepare(comp1.prepend_effects[0], engine)
        self.assertIsNotNone(prep2.request)
        self.assertIsInstance(prep2.request.choice, ObjectChoice)
        self.assertEqual(prep2.request.public_context["actor"], "B")
        self.assertIn(my_creature.ref, prep2.request.choice.legal_refs)
        self.assertIn(opp_creature.ref, prep2.request.choice.legal_refs)
        self.assertIn(mogg.ref, prep2.request.choice.legal_refs)

        comp2 = handler.complete(
            SimpleNamespace(effect=prep2.continuation_effect),
            {"opponent_target_ref": [my_creature.ref]},
            engine,
        )
        self.assertEqual(len(comp2.intents), 1)
        intent_win = comp2.intents[0]
        self.assertIsInstance(intent_win, MoggAssassinIntent)

        # Win flip -> opponent's creature destroyed, own creature survives
        actor, res = execute_p2_b3_57_intent(engine, intent_win)
        self.assertEqual(actor, "A")
        self.assertTrue(res["flipped"])
        self.assertTrue(res["won"])
        self.assertEqual(res["destroyed_ref"], opp_creature.ref)
        self.assertEqual(opp_creature.zone, "graveyard")
        self.assertEqual(my_creature.zone, "battlefield")

        # Lose flip -> opponent's chosen creature destroyed
        opp_creature_2 = _add_card(
            engine,
            ref="opp_bear_2",
            oracle_id=MOGG_ASSASSIN_ORACLE_ID,
            printed_name="Opponent Bear 2",
            owner="B",
            type_line="Creature — Bear",
        )
        intent_lose = MoggAssassinIntent(
            actor="A",
            source_ref=mogg.ref,
            stack_ref="stk_mogg_2",
            controller_target_ref=opp_creature_2.ref,
            opponent_actor="B",
            opponent_target_ref=my_creature.ref,
            won_override=False,
        )
        _, res_lose = execute_p2_b3_57_intent(engine, intent_lose)
        self.assertTrue(res_lose["flipped"])
        self.assertFalse(res_lose["won"])
        self.assertEqual(res_lose["destroyed_ref"], my_creature.ref)
        self.assertEqual(my_creature.zone, "graveyard")
        self.assertEqual(opp_creature_2.zone, "battlefield")

    def test_mogg_assassin_fizzle_indestructible_and_no_targets_p2_sb_117(self) -> None:
        engine = _build_engine(self.db)
        mogg = _add_card(
            engine,
            ref="mogg_1",
            oracle_id=MOGG_ASSASSIN_ORACLE_ID,
            printed_name=MOGG_ASSASSIN_NAME,
            owner="A",
            type_line="Creature — Goblin Assassin",
        )
        # No opponent creatures -> auto-continues cleanly
        handler = default_semantic_choice_registry().handler_for_operation(MOGG_ASSASSIN_OP)
        prep = handler.prepare(
            {"op": MOGG_ASSASSIN_OP, "p2_b3_57_version": 1, "_actor": "A", "_source_ref": mogg.ref},
            engine,
        )
        self.assertIsInstance(prep, SemanticChoicePreparation)
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(prep.preparation_intents, ())

        # Both targets illegal -> fizzles, no flip
        _, fizz = execute_p2_b3_57_intent(
            engine,
            MoggAssassinIntent(
                actor="A",
                source_ref=mogg.ref,
                stack_ref="stk_fizz",
                controller_target_ref="missing_1",
                opponent_actor="B",
                opponent_target_ref="missing_2",
            ),
        )
        self.assertTrue(fizz["fizzled"])
        self.assertFalse(fizz["flipped"])
        self.assertEqual(fizz["outcome"], "fizzled")

        # Indestructible target survives destruction
        ind_opp = _add_card(
            engine,
            ref="ind_1",
            oracle_id=MOGG_ASSASSIN_ORACLE_ID,
            printed_name="Indestructible Bear",
            owner="B",
            type_line="Creature — Bear",
            annotations={"indestructible": True},
        )
        _, ind_res = execute_p2_b3_57_intent(
            engine,
            MoggAssassinIntent(
                actor="A",
                source_ref=mogg.ref,
                stack_ref="stk_ind",
                controller_target_ref=ind_opp.ref,
                opponent_actor="B",
                opponent_target_ref=mogg.ref,
                won_override=True,
            ),
        )
        self.assertTrue(ind_res["indestructible_prevented"])
        self.assertIsNone(ind_res["destroyed_ref"])
        self.assertEqual(ind_opp.zone, "battlefield")
        self.assertTrue(any(e.code == MOGG_ASSASSIN_EVENT for e in engine.state.events))

    def test_planar_chaos_upkeep_win_and_lose_p2_sb_117(self) -> None:
        engine = _build_engine(self.db)
        pc = _add_card(
            engine,
            ref="pc_1",
            oracle_id=PLANAR_CHAOS_ORACLE_ID,
            printed_name=PLANAR_CHAOS_NAME,
            owner="A",
            type_line="Enchantment",
        )
        handler = default_semantic_choice_registry().handler_for_operation(PLANAR_CHAOS_UPKEEP_OP)
        prep = handler.prepare(
            {
                "op": PLANAR_CHAOS_UPKEEP_OP,
                "p2_b3_57_version": 1,
                "_actor": "A",
                "_source_ref": pc.ref,
                "_stack_ref": "stk_upkeep_win",
                "won_override": True,
            },
            engine,
        )
        self.assertIsInstance(prep, SemanticChoicePreparation)
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertIsInstance(prep.preparation_intents[0], PlanarChaosUpkeepIntent)

        _, res_win = execute_p2_b3_57_intent(engine, prep.preparation_intents[0])
        self.assertTrue(res_win["won"])
        self.assertFalse(res_win["sacrificed"])
        self.assertEqual(pc.zone, "battlefield")

        _, res_lose = execute_p2_b3_57_intent(
            engine,
            PlanarChaosUpkeepIntent(
                actor="A",
                source_ref=pc.ref,
                stack_ref="stk_upkeep_lose",
                won_override=False,
            ),
        )
        self.assertFalse(res_lose["won"])
        self.assertTrue(res_lose["sacrificed"])
        self.assertEqual(pc.zone, "graveyard")
        self.assertTrue(any(e.code == PLANAR_CHAOS_UPKEEP_EVENT for e in engine.state.events))

    def test_planar_chaos_cast_trigger_counter_and_allow_p2_sb_117(self) -> None:
        engine = _build_engine(self.db)
        pc = _add_card(
            engine,
            ref="pc_1",
            oracle_id=PLANAR_CHAOS_ORACLE_ID,
            printed_name=PLANAR_CHAOS_NAME,
            owner="A",
            type_line="Enchantment",
        )
        spell_card_win = _add_card(
            engine,
            ref="spell_card_win",
            oracle_id=PLANAR_CHAOS_ORACLE_ID,
            printed_name="Opponent Spell Win",
            owner="B",
            zone="stack",
            type_line="Instant",
        )
        stk_win = StackItem(
            ref="stk_spell_win",
            stack_id=1,
            label="Opponent Spell Win",
            kind="spell",
            controller="B",
            card_object_id=spell_card_win.object_id,
            source_object_id=spell_card_win.object_id,
        )
        engine.state.stack.append(stk_win)

        # Caster B wins flip -> spell remains on stack
        actor_w, res_win = execute_p2_b3_57_intent(
            engine,
            PlanarChaosCastIntent(
                actor="A",
                source_ref=pc.ref,
                stack_ref="stk_pc_trig_1",
                caster="B",
                spell_stack_ref=stk_win.ref,
                won_override=True,
            ),
        )
        self.assertEqual(actor_w, "B")
        self.assertTrue(res_win["won"])
        self.assertFalse(res_win["countered"])
        self.assertIn(stk_win, engine.state.stack)

        # Caster B loses flip -> spell countered and moved to B's graveyard
        actor_l, res_lose = execute_p2_b3_57_intent(
            engine,
            PlanarChaosCastIntent(
                actor="A",
                source_ref=pc.ref,
                stack_ref="stk_pc_trig_2",
                caster="B",
                spell_stack_ref=stk_win.ref,
                won_override=False,
            ),
        )
        self.assertEqual(actor_l, "B")
        self.assertFalse(res_lose["won"])
        self.assertTrue(res_lose["countered"])
        self.assertNotIn(stk_win, engine.state.stack)
        self.assertEqual(spell_card_win.zone, "graveyard")

        # Can't be countered spell survives even on lost flip
        spell_card_cbc = _add_card(
            engine,
            ref="spell_card_cbc",
            oracle_id=PLANAR_CHAOS_ORACLE_ID,
            printed_name="Uncounterable Spell",
            owner="B",
            zone="stack",
            type_line="Instant",
        )
        stk_cbc = StackItem(
            ref="stk_spell_cbc",
            stack_id=2,
            label="Uncounterable Spell",
            kind="spell",
            controller="B",
            card_object_id=spell_card_cbc.object_id,
            source_object_id=spell_card_cbc.object_id,
            context={"cant_be_countered": True},
        )
        engine.state.stack.append(stk_cbc)
        _, res_cbc = execute_p2_b3_57_intent(
            engine,
            PlanarChaosCastIntent(
                actor="A",
                source_ref=pc.ref,
                stack_ref="stk_pc_trig_3",
                caster="B",
                spell_stack_ref=stk_cbc.ref,
                won_override=False,
            ),
        )
        self.assertTrue(res_cbc["cant_be_countered"])
        self.assertFalse(res_cbc["countered"])
        self.assertIn(stk_cbc, engine.state.stack)
        self.assertTrue(any(e.code == PLANAR_CHAOS_CAST_EVENT for e in engine.state.events))

    def test_bind_p2_b3_57_effect_and_validation_p2_sb_117(self) -> None:
        engine = _build_engine(self.db)
        pc = _add_card(
            engine,
            ref="pc_1",
            oracle_id=PLANAR_CHAOS_ORACLE_ID,
            printed_name=PLANAR_CHAOS_NAME,
            owner="A",
            type_line="Enchantment",
        )
        item = StackItem(
            ref="stk_trig_1",
            stack_id=10,
            label="Planar Chaos trigger",
            kind="triggered_ability",
            controller="A",
            source_object_id=pc.object_id,
            context={"caster": "B", "spell_stack_ref": "stk_spell_99"},
        )
        bound = bind_p2_b3_57_effect(
            engine,
            item,
            {"op": PLANAR_CHAOS_CAST_OP, "p2_b3_57_version": 1},
        )
        self.assertEqual(bound["_actor"], "A")
        self.assertEqual(bound["_source_ref"], pc.ref)
        self.assertEqual(bound["_stack_ref"], "stk_trig_1")
        self.assertEqual(bound["_caster"], "B")
        self.assertEqual(bound["_spell_stack_ref"], "stk_spell_99")

        with self.assertRaises(SemanticNodeError):
            bind_p2_b3_57_effect(
                engine,
                item,
                {"op": PLANAR_CHAOS_CAST_OP, "p2_b3_57_version": 99},
            )

        handler = default_semantic_choice_registry().handler_for_operation(MOGG_ASSASSIN_OP)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare({"op": MOGG_ASSASSIN_OP, "p2_b3_57_version": 2, "_actor": "A"}, engine)


if __name__ == "__main__":
    unittest.main()
