"""Stage B E2E tests for P2 Batch ``p2-b3-44`` (``p2-sb-104``).

Covers:
1. Crystalline Giant (``49a46cfa-f2e9-4718-a6cb-47dbb0792b56``)
2. Declaration in Stone (``49554441-bb48-4829-b8d6-55e687a6c2e2``)
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.characteristic_evaluation import type_parts
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, SemanticChoiceError
from quorune.semantic_choices.p2_tokens_counters_15_choices import DeclarationInStoneTargetChoiceHandler
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_tokens_counters_17_runtime import (
    CRYSTALLINE_GIANT_COUNTER_POOL,
    CRYSTALLINE_GIANT_NAME,
    CRYSTALLINE_GIANT_OP,
    CRYSTALLINE_GIANT_ORACLE_ID,
    CrystallineGiantCombatCounterIntent,
    DECLARATION_IN_STONE_NAME,
    DECLARATION_IN_STONE_OP,
    DECLARATION_IN_STONE_ORACLE_ID,
    DeclarationInStoneResolveIntent,
    P2_B3_44_ORACLE_IDS,
    bind_p2_b3_44_effect,
    execute_p2_b3_44_intent,
    missing_crystalline_giant_counters,
    queue_crystalline_giant_combat_trigger,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_44.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_104.json"


def _db_path() -> str:
    env_path = os.environ.get("MTG_CARD_DB")
    if env_path and Path(env_path).exists():
        return env_path
    fallback = Path(r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3")
    if fallback.exists():
        return str(fallback)
    raise unittest.SkipTest("MTG_CARD_DB not available")


def _make_engine(
    seats: tuple[str, ...] = ("A", "B"),
    *,
    game_id: str = "p2-sb-104-game",
    seed: int = 10401,
) -> CommanderEngine:
    db = CardDatabase(_db_path())
    deck = DeckDefinition(
        "P2 SB104 Test",
        (DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Swamp", 40)),
        ("Isamaru, Hound of Konda",),
    )
    decks = {seat: deck for seat in seats}
    engine = CommanderEngine.create(db, decks, first_player=seats[0], config=GameConfig(seed=seed))
    engine.state.game_id = game_id
    for seat in seats:
        player = engine.state.players[seat]
        player.life = 40
        player.zones["hand"].clear()
    return engine


def _put_permanent(
    engine: CommanderEngine,
    owner: str,
    card_name: str,
    *,
    object_id: str,
    ref: str,
    controller: str | None = None,
    is_token: bool = False,
    face_down: bool = False,
) -> CardInstance:
    rec = engine.card_db.lookup(card_name)
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=ctrl,
        zone="battlefield",
        is_token=is_token,
        face_down=face_down,
    )
    engine.state.cards[object_id] = card
    engine.state.players[ctrl].zones["battlefield"].append(object_id)
    return card


def _count_clues(engine: CommanderEngine, seat: str) -> int:
    total = 0
    for oid in engine.state.players[seat].zones["battlefield"]:
        card = engine.state.cards.get(oid)
        if card is None:
            continue
        tl = ""
        if hasattr(engine, "effective_type_line"):
            try:
                tl = str(engine.effective_type_line(card) or "")
            except Exception:
                tl = ""
        if not tl:
            tl = str(getattr(card, "token_type_line", "") or getattr(card, "type_line", "") or "")
        if not tl and hasattr(card, "token_characteristics"):
            tl = str((getattr(card, "token_characteristics") or {}).get("type_line", "") or "")
        types, subtypes, _ = type_parts(tl)
        if card.printed_name in {"Clue", "Clue Token"} or ("artifact" in types and "clue" in subtypes):
            total += 1
    return total


class P2Sb104WireAndRegistryTests(unittest.TestCase):
    def test_wire_spec_and_registry_registration_p2_sb_104(self) -> None:
        self.assertTrue(SPEC_PATH.exists(), f"Missing {SPEC_PATH}")
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        loaded = load_p2_wire_spec_handlers()
        handler_names = {face_name for h in loaded for face_name in h.face_names}
        self.assertIn(CRYSTALLINE_GIANT_NAME, handler_names)
        self.assertIn(DECLARATION_IN_STONE_NAME, handler_names)

        expected_ops = {
            CRYSTALLINE_GIANT_NAME: CRYSTALLINE_GIANT_OP,
            DECLARATION_IN_STONE_NAME: DECLARATION_IN_STONE_OP,
        }
        db = CardDatabase(_db_path())
        for name, expected_oid in P2_B3_44_ORACLE_IDS.items():
            rec = db.lookup(name)
            self.assertEqual(rec.oracle_id, expected_oid)
            compiled = compile_oracle_card(rec)
            for residual in compiled.material_residuals:
                self.assertEqual(
                    residual.kind,
                    "dependency_contract",
                    f"{name} has unexpected residual: {residual}",
                )
                self.assertTrue(
                    residual.blockers and all(b.startswith("capability:") for b in residual.blockers),
                    f"{name} residual blockers should all be capability refs: {residual}",
                )
            emitted_ops = {
                eff.get("op")
                for face in compiled.faces
                for node in face.nodes
                for eff in node.effects
            }
            self.assertIn(expected_ops[name], emitted_ops, f"{name} missing wired op {expected_ops[name]}")

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(DECLARATION_IN_STONE_OP)
        self.assertIsInstance(handler, DeclarationInStoneTargetChoiceHandler)


class P2Sb104CrystallineGiantTests(unittest.TestCase):
    def test_crystalline_giant_gains_all_ten_distinct_counters_then_none_p2_sb_104(self) -> None:
        engine = _make_engine(seed=10402)
        giant = _put_permanent(
            engine,
            "A",
            CRYSTALLINE_GIANT_NAME,
            object_id="obj:giant:1",
            ref="p:giant:1",
        )
        gained: list[str] = []
        for idx in range(10):
            item = queue_crystalline_giant_combat_trigger(engine, giant, active_seat="A")
            self.assertIsNotNone(item)
            bound = bind_p2_b3_44_effect(
                engine,
                item,
                {"op": CRYSTALLINE_GIANT_OP, "p2_b3_44_version": 1},
            )
            self.assertIsNotNone(bound)
            intent = CrystallineGiantCombatCounterIntent(
                actor="A",
                stack_ref=item.ref,
                source_object_id=giant.object_id,
                source_ref=giant.ref,
            )
            actor, result = execute_creation_intent(engine, intent)
            self.assertEqual(actor, "A")
            chosen = result["chosen_counter"]
            self.assertIn(chosen, CRYSTALLINE_GIANT_COUNTER_POOL)
            self.assertNotIn(chosen, gained)
            gained.append(chosen)
            self.assertEqual(giant.counters[chosen], 1)

        self.assertEqual(set(gained), set(CRYSTALLINE_GIANT_COUNTER_POOL))
        self.assertEqual(missing_crystalline_giant_counters(giant), ())

        # 11th trigger places no counter.
        item_11 = queue_crystalline_giant_combat_trigger(engine, giant, active_seat="A")
        self.assertIsNotNone(item_11)
        _, result_11 = execute_p2_b3_44_intent(
            engine,
            CrystallineGiantCombatCounterIntent(
                actor="A",
                stack_ref=item_11.ref,
                source_object_id=giant.object_id,
                source_ref=giant.ref,
            ),
        )
        self.assertIsNone(result_11["chosen_counter"])
        self.assertEqual(sum(giant.counters.values()), 10)

    def test_crystalline_giant_skips_preexisting_counters_p2_sb_104(self) -> None:
        engine = _make_engine(seed=10403)
        giant = _put_permanent(
            engine,
            "A",
            CRYSTALLINE_GIANT_NAME,
            object_id="obj:giant:pre",
            ref="p:giant:pre",
        )
        preexisting = {"flying", "first strike", "deathtouch", "hexproof", "lifelink", "menace", "reach", "trample", "+1/+1"}
        for kind in preexisting:
            giant.counters[kind] = 1

        self.assertEqual(missing_crystalline_giant_counters(giant), ("vigilance",))
        _, result = execute_p2_b3_44_intent(
            engine,
            CrystallineGiantCombatCounterIntent(
                actor="A",
                stack_ref="s:pre",
                source_object_id=giant.object_id,
                source_ref=giant.ref,
            ),
        )
        self.assertEqual(result["chosen_counter"], "vigilance")
        self.assertEqual(giant.counters["vigilance"], 1)

    def test_crystalline_giant_only_triggers_on_controllers_turn_and_noops_if_absent_p2_sb_104(self) -> None:
        engine = _make_engine(seed=10404)
        giant = _put_permanent(
            engine,
            "A",
            CRYSTALLINE_GIANT_NAME,
            object_id="obj:giant:off",
            ref="p:giant:off",
        )
        self.assertIsNone(queue_crystalline_giant_combat_trigger(engine, giant, active_seat="B"))

        # Leaves battlefield before resolution -> clean no-op.
        giant.zone = "graveyard"
        _, result = execute_p2_b3_44_intent(
            engine,
            CrystallineGiantCombatCounterIntent(
                actor="A",
                stack_ref="s:absent",
                source_object_id=giant.object_id,
                source_ref=giant.ref,
            ),
        )
        self.assertTrue(result["source_absent"])
        self.assertIsNone(result["chosen_counter"])


class P2Sb104DeclarationInStoneTests(unittest.TestCase):
    def test_declaration_in_stone_exiles_same_name_and_investigates_for_nontokens_p2_sb_104(self) -> None:
        engine = _make_engine(seats=("A", "B", "C"), seed=10405)
        b_bear_1 = _put_permanent(engine, "B", "Bear Cub", object_id="obj:b:bear1", ref="p:b:bear1")
        b_bear_2 = _put_permanent(engine, "B", "Bear Cub", object_id="obj:b:bear2", ref="p:b:bear2")
        b_bear_tok = _put_permanent(engine, "B", "Bear Cub", object_id="obj:b:tok", ref="p:b:tok", is_token=True)
        b_other = _put_permanent(engine, "B", "Grizzly Bears", object_id="obj:b:other", ref="p:b:other")
        c_bear = _put_permanent(engine, "C", "Bear Cub", object_id="obj:c:bear", ref="p:c:bear")

        intent = DeclarationInStoneResolveIntent(
            actor="A",
            stack_ref="s:dis:1",
            target_object_id=b_bear_1.object_id,
            target_ref=b_bear_1.ref,
        )
        actor, result = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertFalse(result["fizzled"])
        self.assertEqual(result["target_controller"], "B")
        self.assertEqual(
            set(result["exiled_object_ids"]),
            {b_bear_1.object_id, b_bear_2.object_id, b_bear_tok.object_id},
        )
        self.assertEqual(result["nontoken_exiled_count"], 2)
        self.assertEqual(b_other.zone, "battlefield")
        self.assertEqual(c_bear.zone, "battlefield")
        # Target's controller (B) investigates twice, NOT caster (A).
        self.assertEqual(_count_clues(engine, "B"), 2)
        self.assertEqual(_count_clues(engine, "A"), 0)
        b_tracker = engine.state.players["B"].stats.get("investigated_count_by_turn", {})
        self.assertEqual(b_tracker.get(str(engine.state.turn_sequence)), 2)

    def test_declaration_in_stone_tokens_only_yield_zero_clues_and_fizzle_p2_sb_104(self) -> None:
        engine = _make_engine(seed=10406)
        tok1 = _put_permanent(engine, "B", "Bear Cub", object_id="obj:t1", ref="p:t1", is_token=True)
        tok2 = _put_permanent(engine, "B", "Bear Cub", object_id="obj:t2", ref="p:t2", is_token=True)

        _, result = execute_p2_b3_44_intent(
            engine,
            DeclarationInStoneResolveIntent(
                actor="A",
                stack_ref="s:dis:tok",
                target_object_id=tok1.object_id,
                target_ref=tok1.ref,
            ),
        )
        self.assertFalse(result["fizzled"])
        self.assertEqual(set(result["exiled_object_ids"]), {tok1.object_id, tok2.object_id})
        self.assertEqual(result["nontoken_exiled_count"], 0)
        self.assertEqual(_count_clues(engine, "B"), 0)

        # Target no longer on battlefield -> fizzles cleanly.
        _, fizz = execute_p2_b3_44_intent(
            engine,
            DeclarationInStoneResolveIntent(
                actor="A",
                stack_ref="s:dis:fizz",
                target_object_id=tok1.object_id,
                target_ref=tok1.ref,
            ),
        )
        self.assertTrue(fizz["fizzled"])
        self.assertEqual(fizz["nontoken_exiled_count"], 0)

    def test_declaration_in_stone_face_down_only_exiles_target_p2_sb_104(self) -> None:
        engine = _make_engine(seed=10407)
        fd1 = _put_permanent(engine, "B", "Bear Cub", object_id="obj:fd1", ref="p:fd1", face_down=True)
        fd2 = _put_permanent(engine, "B", "Bear Cub", object_id="obj:fd2", ref="p:fd2", face_down=True)

        _, result = execute_p2_b3_44_intent(
            engine,
            DeclarationInStoneResolveIntent(
                actor="A",
                stack_ref="s:dis:fd",
                target_object_id=fd1.object_id,
                target_ref=fd1.ref,
            ),
        )
        self.assertEqual(result["exiled_object_ids"], (fd1.object_id,))
        self.assertEqual(fd2.zone, "battlefield")
        self.assertEqual(result["nontoken_exiled_count"], 1)
        self.assertEqual(_count_clues(engine, "B"), 1)

    def test_declaration_in_stone_choice_handler_prepare_and_complete_p2_sb_104(self) -> None:
        handler = DeclarationInStoneTargetChoiceHandler()
        ctx = SimpleNamespace(
            actor="A",
            stack_controller="A",
            stack_ref="s:dis:choice",
            query=SimpleNamespace(active_seats=("A", "B")),
        )
        prep = handler.prepare(
            {
                "op": DECLARATION_IN_STONE_OP,
                "p2_b3_44_version": 1,
                "controller": "A",
                "stack_ref": "s:dis:choice",
                "eligible_refs": ("p:b:1", "p:b:2"),
                "eligible_object_ids": ("obj:b:1", "obj:b:2"),
            },
            ctx,
        )
        self.assertIsNotNone(prep.request)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_ref": "p:illegal"}, ctx)

        comp = handler.complete(prep.continuation_effect, {"target_ref": "p:b:2"}, ctx)
        self.assertEqual(len(comp.intents), 1)
        intent = comp.intents[0]
        self.assertIsInstance(intent, DeclarationInStoneResolveIntent)
        self.assertEqual(intent.target_ref, "p:b:2")
        self.assertEqual(intent.target_object_id, "obj:b:2")

        # Empty battlefield -> auto-continue.
        empty_prep = handler.prepare(
            {
                "op": DECLARATION_IN_STONE_OP,
                "p2_b3_44_version": 1,
                "controller": "A",
                "stack_ref": "s:dis:empty",
                "eligible_refs": (),
                "eligible_object_ids": (),
            },
            ctx,
        )
        self.assertIsInstance(empty_prep.auto_continue, AutoContinue)


if __name__ == "__main__":
    unittest.main()
