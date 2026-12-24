"""Focused Stage B tests for P2 Batch 4 ``p2-sb-177`` (``p2-b4-57``).

Covers:
1. Alliance of Arms (``be2a4595-4378-4af8-8368-e3b2bb3cb5bb``)
2. Death Mutation (``6f705338-b00b-4a6d-924f-443e7c5670b7``)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.tokens_counters_10_runtime import (
    ALLIANCE_OF_ARMS_OP,
    ALLIANCE_OF_ARMS_ORACLE_ID,
    ALLIANCE_OF_ARMS_RESOLVED_EVENT,
    ALLIANCE_OF_ARMS_STATS_KEY,
    AllianceOfArmsIntent,
    DEATH_MUTATION_FIZZLED_EVENT,
    DEATH_MUTATION_OP,
    DEATH_MUTATION_ORACLE_ID,
    DEATH_MUTATION_RESOLVED_EVENT,
    DEATH_MUTATION_STATS_KEY,
    DeathMutationIntent,
    bind_p2_b4_57_effect,
    creature_mana_value,
    join_forces_turn_order,
    legal_targets_for_death_mutation,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_57.json"
FRAGMENT_PATH = REPO_ROOT / "tests" / "fixtures" / "cap-fragments" / "p2_sb_177.json"


def _make_deck(name: str, commander_name: str, filler_name: str = "Plains") -> DeckDefinition:
    return DeckDefinition(
        name=name,
        entries=(
            DeckEntry(commander_name, 1, "commander"),
            DeckEntry(filler_name, 99, "mainboard"),
        ),
        commanders=(commander_name,),
    )


class TestP2Sb177(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _new_engine(self, *, seed: int = 177) -> CommanderEngine:
        decks = {
            "p1": _make_deck("D1", "Isamaru, Hound of Konda", "Plains"),
            "p2": _make_deck("D2", "Isamaru, Hound of Konda", "Plains"),
            "p3": _make_deck("D3", "Isamaru, Hound of Konda", "Plains"),
        }
        return CommanderEngine.create(
            self.db,
            decks,
            first_player="p1",
            config=GameConfig(seed=seed),
        )

    def _put_card_on_bf(
        self,
        engine: CommanderEngine,
        *,
        oid: str,
        ref: str,
        name: str,
        controller: str,
        type_line: str,
        mana_cost: str = "",
        mana_value: int | None = None,
        colors: tuple[str, ...] = (),
        keywords: tuple[str, ...] = (),
        oracle_id: str | None = None,
        extra_annotations: dict | None = None,
    ) -> CardInstance:
        anns: dict = {
            "type_line": type_line,
            "mana_cost": mana_cost,
            "colors": list(colors),
            "keywords": list(keywords),
            "is_creature": "creature" in type_line.lower(),
        }
        if mana_value is not None:
            anns["mana_value"] = mana_value
        if extra_annotations:
            anns.update(extra_annotations)
        card = CardInstance(
            object_id=oid,
            ref=ref,
            oracle_id=oracle_id or self.db.lookup("Isamaru, Hound of Konda").oracle_id,
            printed_name=name,
            marked_damage=0,
            annotations=anns,
            zone="battlefield",
            owner=controller,
            controller=controller,
        )
        engine.state.cards[oid] = card
        bf = engine.state.players[controller].zones.get("battlefield")
        if isinstance(bf, list) and oid not in bf:
            bf.append(oid)
        elif isinstance(bf, set):
            bf.add(oid)
        return card

    def test_wire_spec_registry_and_fragment_p2_sb_177(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            rec = self.db.lookup(handler["card_name"])
            self.assertIsNotNone(rec)
            self.assertEqual(
                handler["nodes"][0]["match"]["exact_material"],
                rec.oracle_text,
            )

        registry = default_semantic_choice_registry()
        self.assertIn(ALLIANCE_OF_ARMS_OP, registry.operations)
        self.assertIn(DEATH_MUTATION_OP, registry.operations)
        self.assertIn(AllianceOfArmsIntent, CREATION_INTENT_TYPES)
        self.assertIn(DeathMutationIntent, CREATION_INTENT_TYPES)

        frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["batch_id"], "p2-sb-177")
        self.assertNotIn("test_modules", frag)
        oid_by_name = {c["name"]: c["oracle_id"] for c in frag["cards"]}
        self.assertEqual(oid_by_name["Alliance of Arms"], ALLIANCE_OF_ARMS_ORACLE_ID)
        self.assertEqual(oid_by_name["Death Mutation"], DEATH_MUTATION_ORACLE_ID)

    def test_alliance_of_arms_sequential_join_forces_p2_sb_177(self) -> None:
        engine = self._new_engine()
        state = engine.state
        # Mark p3 out of the game; only p1 and p2 participate.
        state.players["p3"].in_game = False
        # Seed mana pools so payments are deducted.
        state.players["p1"].mana_pool = {"W": 2}
        state.players["p2"].mana_pool = {"U": 1, "C": 2}

        order = join_forces_turn_order(engine, "p2")
        self.assertEqual(order, ("p2", "p1"))

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(ALLIANCE_OF_ARMS_OP)
        effect = {
            "op": ALLIANCE_OF_ARMS_OP,
            "p2_b4_57_version": 1,
            "player": "p2",
            "_actor": "p2",
            "_source_object_id": "src_aoa_1",
            "_source_ref": "ref_aoa_1",
        }

        # Step 1: caster p2 chooses to pay 2.
        prep1 = handler.prepare(effect, engine)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.public_context["paying_player"], "p2")
        self.assertEqual(prep1.request.public_context["total_paid_so_far"], 0)
        comp1 = handler.complete(prep1.continuation_effect, {"amount": 2}, engine)
        self.assertEqual(comp1.intents, ())
        self.assertEqual(len(comp1.prepend_effects), 1)

        # Step 2: p1 sees running total 2 and chooses to pay 0.
        prep2 = handler.prepare(comp1.prepend_effects[0], engine)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.public_context["paying_player"], "p1")
        self.assertEqual(prep2.request.public_context["total_paid_so_far"], 2)
        comp2 = handler.complete(prep2.continuation_effect, {"amount": 0}, engine)
        self.assertEqual(len(comp2.intents), 1)
        intent = comp2.intents[0]
        self.assertIsInstance(intent, AllianceOfArmsIntent)

        result = execute_creation_intent(engine, intent)
        self.assertEqual(result["status"], "resolved")
        self.assertEqual(result["total_paid"], 2)
        self.assertEqual(len(result["tokens_by_player"]["p2"]), 2)
        self.assertEqual(len(result["tokens_by_player"]["p1"]), 2)
        self.assertNotIn("p3", result["tokens_by_player"])
        # Verify Soldier token characteristics.
        for oid in result["tokens_by_player"]["p1"] + result["tokens_by_player"]["p2"]:
            tok = state.cards[oid]
            self.assertEqual(tok.printed_name, "Soldier")
            self.assertTrue(tok.annotations["is_token"])
            self.assertEqual(tok.annotations["colors"], ("W",))
            self.assertEqual(tok.annotations["power"], 1)
            self.assertEqual(tok.annotations["toughness"], 1)
        # Verify mana deducted from p2 pool, untouched for p1.
        self.assertEqual(sum(state.players["p2"].mana_pool.values()), 1)
        self.assertEqual(sum(state.players["p1"].mana_pool.values()), 2)
        self.assertEqual(len(state.players["p2"].stats[ALLIANCE_OF_ARMS_STATS_KEY]), 1)
        self.assertTrue(
            any(
                getattr(e, "code", None) == ALLIANCE_OF_ARMS_RESOLVED_EVENT
                for e in state.events
            )
        )

    def test_alliance_of_arms_zero_total_and_pool_clamp_p2_sb_177(self) -> None:
        engine = self._new_engine()
        state = engine.state
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(ALLIANCE_OF_ARMS_OP)

        # Case A: everyone pays 0 -> 0 tokens.
        prep_zero = handler.prepare(
            {
                "op": ALLIANCE_OF_ARMS_OP,
                "p2_b4_57_version": 1,
                "player": "p1",
                "_source_object_id": "src_aoa_z",
                "_source_ref": "ref_aoa_z",
                "payments": {"p1": 0, "p2": 0, "p3": 0},
            },
            engine,
        )
        res_zero = execute_creation_intent(engine, prep_zero.preparation_intents[0])
        self.assertEqual(res_zero["total_paid"], 0)
        for seat in ("p1", "p2", "p3"):
            self.assertEqual(res_zero["tokens_by_player"][seat], [])

        # Case B: p1 requests 5 but pool only has 2 -> clamped to 2.
        state.players["p1"].mana_pool = {"W": 2}
        state.players["p2"].mana_pool = {"C": 0}
        state.players["p3"].mana_pool = {"G": 1}
        prep_clamp = handler.prepare(
            {
                "op": ALLIANCE_OF_ARMS_OP,
                "p2_b4_57_version": 1,
                "player": "p1",
                "_source_object_id": "src_aoa_2",
                "_source_ref": "ref_aoa_2",
                "payments": {"p1": 5, "p2": 3, "p3": 1},
                "enforce_mana_pool": True,
            },
            engine,
        )
        res_clamp = execute_creation_intent(engine, prep_clamp.preparation_intents[0])
        self.assertEqual(res_clamp["paid_by_player"], {"p1": 2, "p2": 0, "p3": 1})
        self.assertEqual(res_clamp["total_paid"], 3)
        self.assertEqual(len(res_clamp["tokens_by_player"]["p1"]), 3)
        self.assertEqual(len(res_clamp["tokens_by_player"]["p2"]), 3)
        self.assertEqual(len(res_clamp["tokens_by_player"]["p3"]), 3)

    def test_death_mutation_destroy_no_regen_and_saprolings_p2_sb_177(self) -> None:
        engine = self._new_engine()
        state = engine.state
        # Target nonblack creature with {X}{2}{G}{G} (MV 4 on battlefield) + regen shield.
        target = self._put_card_on_bf(
            engine,
            oid="tgt_hydra",
            ref="ref_tgt_hydra",
            name="Test Hydra",
            controller="p2",
            type_line="Creature — Hydra",
            mana_cost="{X}{2}{G}{G}",
            colors=("G",),
            extra_annotations={"regeneration_shield": True},
        )
        self.assertEqual(creature_mana_value(engine, target), 4)

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(DEATH_MUTATION_OP)
        prep = handler.prepare(
            {
                "op": DEATH_MUTATION_OP,
                "p2_b4_57_version": 1,
                "player": "p1",
                "_source_object_id": "src_dm_1",
                "_source_ref": "ref_dm_1",
            },
            engine,
        )
        self.assertIsNotNone(prep.request)
        self.assertIn("ref_tgt_hydra", prep.request.choice.legal_refs)

        comp = handler.complete(
            prep.continuation_effect,
            {"target_ref": "ref_tgt_hydra"},
            engine,
        )
        res = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(res["status"], "resolved")
        self.assertTrue(res["destroyed"])
        self.assertFalse(res["can_regenerate"])
        self.assertEqual(res["target_mana_value"], 4)
        self.assertEqual(res["tokens_created"], 4)
        self.assertEqual(target.zone, "graveyard")
        for oid in res["token_object_ids"]:
            tok = state.cards[oid]
            self.assertEqual(tok.controller, "p1")
            self.assertEqual(tok.printed_name, "Saproling")
            self.assertEqual(tok.annotations["colors"], ("G",))
            self.assertEqual(tok.annotations["power"], 1)
            self.assertEqual(tok.annotations["toughness"], 1)
        self.assertTrue(
            any(
                getattr(e, "code", None) == DEATH_MUTATION_RESOLVED_EVENT
                for e in state.events
            )
        )

    def test_death_mutation_fizzle_and_indestructible_p2_sb_177(self) -> None:
        engine = self._new_engine()
        state = engine.state
        self._put_card_on_bf(
            engine,
            oid="blk_cre",
            ref="ref_blk_cre",
            name="Dark Knight",
            controller="p2",
            type_line="Creature — Knight",
            mana_cost="{B}{B}",
            colors=("B",),
        )
        self._put_card_on_bf(
            engine,
            oid="hex_cre",
            ref="ref_hex_cre",
            name="Slippery Elf",
            controller="p2",
            type_line="Creature — Elf",
            mana_cost="{1}{G}",
            colors=("G",),
            keywords=("Hexproof",),
        )
        indestr = self._put_card_on_bf(
            engine,
            oid="ind_cre",
            ref="ref_ind_cre",
            name="Sturdy Golem",
            controller="p2",
            type_line="Artifact Creature — Golem",
            mana_cost="{3}",
            colors=(),
            keywords=("Indestructible",),
        )
        legal = legal_targets_for_death_mutation(engine, "p1")
        self.assertNotIn("ref_blk_cre", legal)
        self.assertNotIn("ref_hex_cre", legal)
        self.assertIn("ref_ind_cre", legal)

        # Case A: target turned black before resolution -> fizzles with 0 tokens.
        fizzle_intent = DeathMutationIntent(
            controller="p1",
            source_ref="ref_dm_f",
            source_object_id="src_dm_f",
            target_ref="ref_blk_cre",
            target_object_id="blk_cre",
        )
        res_fizzle = execute_creation_intent(engine, fizzle_intent)
        self.assertEqual(res_fizzle["status"], "fizzled")
        self.assertFalse(res_fizzle["destroyed"])
        self.assertEqual(res_fizzle["tokens_created"], 0)
        self.assertEqual(state.cards["blk_cre"].zone, "battlefield")
        self.assertTrue(
            any(
                getattr(e, "code", None) == DEATH_MUTATION_FIZZLED_EVENT
                for e in state.events
            )
        )

        # Case B: indestructible legal target stays on BF AND still makes 3 Saprolings.
        ind_intent = DeathMutationIntent(
            controller="p1",
            source_ref="ref_dm_i",
            source_object_id="src_dm_i",
            target_ref="ref_ind_cre",
            target_object_id="ind_cre",
        )
        res_ind = execute_creation_intent(engine, ind_intent)
        self.assertEqual(res_ind["status"], "resolved")
        self.assertFalse(res_ind["destroyed"])
        self.assertEqual(res_ind["destroy_reason"], "indestructible")
        self.assertEqual(res_ind["tokens_created"], 3)
        self.assertEqual(indestr.zone, "battlefield")
        self.assertEqual(len(state.players["p1"].stats[DEATH_MUTATION_STATS_KEY]), 2)

        # Stack effect binding smoke check.
        item = StackItem(
            ref="stk_dm",
            stack_id="1",
            label="Death Mutation",
            kind="spell",
            controller="p1",
            source_object_id="src_dm_i",
            context={"target_ref": "ref_ind_cre"},
        )
        bound = bind_p2_b4_57_effect(
            engine,
            item,
            {"op": DEATH_MUTATION_OP, "p2_b4_57_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["player"], "p1")
        self.assertEqual(bound["target_ref"], "ref_ind_cre")


if __name__ == "__main__":
    unittest.main()
