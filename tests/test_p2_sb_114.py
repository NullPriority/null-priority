"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-114`` (``p2-b3-54``).

Covers 2 cards:
1. Goblin Archaeologist (``7d61dd63-7c39-4d43-ba8e-a4e1b98c2192``, DST)
   - ``{R}, {T}: Flip a coin. If you win the flip, destroy target artifact and
     untap this creature. If you lose the flip, sacrifice this creature.``
2. Goblin Kaboomist (``5209e1da-aeed-45b3-9640-c2db121d6612``, M15)
   - ``At the beginning of your upkeep, create a colorless artifact token named
     Land Mine with "{R}, Sacrifice this token: This token deals 2 damage to
     target attacking creature without flying." Then flip a coin. If you lose
     the flip, this creature deals 2 damage to itself.``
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
from quorune.model import CardInstance
from quorune.rules.random_selection import flip_fixed_coin
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_goblin_runtime import (
    GOBLIN_ARCHAEOLOGIST_CAPABILITY,
    GOBLIN_ARCHAEOLOGIST_EVENT,
    GOBLIN_ARCHAEOLOGIST_NAME,
    GOBLIN_ARCHAEOLOGIST_OP,
    GOBLIN_ARCHAEOLOGIST_ORACLE_ID,
    GOBLIN_KABOOMIST_CAPABILITY,
    GOBLIN_KABOOMIST_EVENT,
    GOBLIN_KABOOMIST_NAME,
    GOBLIN_KABOOMIST_OP,
    GOBLIN_KABOOMIST_ORACLE_ID,
    LAND_MINE_ABILITY_TEXT,
    GoblinArchaeologistIntent,
    GoblinKaboomistUpkeepIntent,
    bind_p2_b3_54_effect,
)
from session_fixture_support import create_seeded_engine
from tests.engine_card_fixture_support import _build_card_instance, place_zone_card


def _make_decks(db: CardDatabase) -> dict[str, DeckDefinition]:
    entries_a = [
        DeckEntry("Krenko, Mob Boss", 1, "commander"),
        DeckEntry(GOBLIN_ARCHAEOLOGIST_NAME, 1, "mainboard"),
        DeckEntry(GOBLIN_KABOOMIST_NAME, 1, "mainboard"),
        DeckEntry("Sol Ring", 1, "mainboard"),
        DeckEntry("Mountain", 96, "mainboard"),
    ]
    entries_b = [
        DeckEntry("Krenko, Mob Boss", 1, "commander"),
        DeckEntry("Sol Ring", 1, "mainboard"),
        DeckEntry("Mountain", 98, "mainboard"),
    ]
    return {
        "p1": DeckDefinition(
            name="P2 SB 114 Alice",
            commanders=("Krenko, Mob Boss",),
            entries=tuple(entries_a),
        ),
        "p2": DeckDefinition(
            name="P2 SB 114 Bob",
            commanders=("Krenko, Mob Boss",),
            entries=tuple(entries_b),
        ),
    }


def _make_engine(db: CardDatabase, *, seed: int = 114) -> CommanderEngine:
    return create_seeded_engine(db, _make_decks(db), seed=seed, first_player="p1")


def _place_permanent(
    engine: CommanderEngine,
    db: CardDatabase,
    card_name: str,
    *,
    owner: str = "p1",
    controller: str | None = None,
    tapped: bool = False,
    annotations: dict | None = None,
    oid: str | None = None,
) -> CardInstance:
    rec = db.lookup(card_name)
    object_id = oid or f"test:{card_name.lower().replace(' ', '_')}:{len(engine.state.cards) + 1}"
    target = getattr(engine, "state", engine)
    card = _build_card_instance(
        object_id=object_id,
        ref=f"ref:{object_id}",
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=controller,
        zone="battlefield",
        tapped=tapped,
        annotations=annotations,
    )
    return place_zone_card(target, card, seat=card.controller, strict=True)


def _find_seed(instruction_key: str, seat: str, want_win: bool) -> int:
    for seed in range(1, 500):
        if flip_fixed_coin(seed=seed, instruction_key=instruction_key, seat=seat) is want_win:
            return seed
    raise AssertionError(f"Could not find seed with want_win={want_win}")


class P2Sb114Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_p2_sb_114_wire_spec_and_registry(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b3_54.json"
        )
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(len(raw["handlers"]), 2)
        for handler_doc in raw["handlers"]:
            self.assertNotIn("oracle_id", handler_doc)
            self.assertNotIn("oracle_text_hash", handler_doc)

        loaded = load_p2_wire_spec_handlers()
        names = {f for h in loaded for f in h.face_names}
        self.assertIn(GOBLIN_ARCHAEOLOGIST_NAME, names)
        self.assertIn(GOBLIN_KABOOMIST_NAME, names)

        self.assertEqual(
            self.db.lookup(GOBLIN_ARCHAEOLOGIST_NAME).oracle_id,
            GOBLIN_ARCHAEOLOGIST_ORACLE_ID,
        )
        self.assertEqual(
            self.db.lookup(GOBLIN_KABOOMIST_NAME).oracle_id,
            GOBLIN_KABOOMIST_ORACLE_ID,
        )

        registry = default_semantic_choice_registry()
        arch_handler = registry.handler_for_operation(GOBLIN_ARCHAEOLOGIST_OP)
        kaboom_handler = registry.handler_for_operation(GOBLIN_KABOOMIST_OP)
        self.assertIsNotNone(arch_handler)
        self.assertIsNotNone(kaboom_handler)
        self.assertIn(GOBLIN_ARCHAEOLOGIST_CAPABILITY, arch_handler.capability_dependencies)
        self.assertIn(GOBLIN_KABOOMIST_CAPABILITY, kaboom_handler.capability_dependencies)

    def test_p2_sb_114_goblin_archaeologist_choice_prepare_and_complete(self) -> None:
        engine = _make_engine(self.db)
        arch = _place_permanent(engine, self.db, GOBLIN_ARCHAEOLOGIST_NAME, owner="p1", tapped=True)
        ring = _place_permanent(engine, self.db, "Sol Ring", owner="p2")
        mtn = _place_permanent(engine, self.db, "Mountain", owner="p2")

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(GOBLIN_ARCHAEOLOGIST_OP)
        effect = {
            "op": GOBLIN_ARCHAEOLOGIST_OP,
            "p2_b3_54_version": 1,
            "_actor": "p1",
            "_source_ref": arch.ref,
            "_stack_ref": "stack:arch:1",
        }
        ctx = SimpleNamespace(actor="p1", query=engine)
        prep = handler.prepare(effect, ctx)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertIn(ring.ref, prep.request.choice.legal_refs)
        self.assertNotIn(mtn.ref, prep.request.choice.legal_refs)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_ref": mtn.ref}, engine)

        completion = handler.complete(prep.continuation_effect, {"target_ref": ring.ref}, engine)
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, GoblinArchaeologistIntent)
        self.assertEqual(intent.target_ref, ring.ref)

    def test_p2_sb_114_goblin_archaeologist_win_destroys_and_untaps(self) -> None:
        stack_ref = "stack:arch:win"
        source_ref = "ref:test:goblin_archaeologist:1"
        target_ref = "ref:test:sol_ring:2"
        key = f"p2_b3_54:goblin_archaeologist:{stack_ref}:{source_ref}:{target_ref}"
        seed = _find_seed(key, "p1", want_win=True)

        engine = _make_engine(self.db, seed=seed)
        arch = _place_permanent(
            engine,
            self.db,
            GOBLIN_ARCHAEOLOGIST_NAME,
            owner="p1",
            tapped=True,
            oid="test:goblin_archaeologist:1",
        )
        ring = _place_permanent(
            engine,
            self.db,
            "Sol Ring",
            owner="p2",
            oid="test:sol_ring:2",
        )
        self.assertEqual(arch.ref, source_ref)
        self.assertEqual(ring.ref, target_ref)

        actor, res = execute_creation_intent(
            engine,
            GoblinArchaeologistIntent(
                actor="p1",
                source_ref=arch.ref,
                target_ref=ring.ref,
                stack_ref=stack_ref,
            ),
        )
        self.assertEqual(actor, "p1")
        self.assertTrue(res["flipped"])
        self.assertTrue(res["won"])
        self.assertTrue(res["destroyed"])
        self.assertTrue(res["untapped"])
        self.assertFalse(res["sacrificed"])
        self.assertEqual(ring.zone, "graveyard")
        self.assertEqual(arch.zone, "battlefield")
        self.assertFalse(arch.tapped)
        self.assertTrue(any(e.code == GOBLIN_ARCHAEOLOGIST_EVENT for e in engine.state.events))

    def test_p2_sb_114_goblin_archaeologist_loss_sacrifices_self(self) -> None:
        stack_ref = "stack:arch:loss"
        source_ref = "ref:test:goblin_archaeologist:1"
        target_ref = "ref:test:sol_ring:2"
        key = f"p2_b3_54:goblin_archaeologist:{stack_ref}:{source_ref}:{target_ref}"
        seed = _find_seed(key, "p1", want_win=False)

        engine = _make_engine(self.db, seed=seed)
        arch = _place_permanent(
            engine,
            self.db,
            GOBLIN_ARCHAEOLOGIST_NAME,
            owner="p1",
            tapped=True,
            oid="test:goblin_archaeologist:1",
        )
        ring = _place_permanent(
            engine,
            self.db,
            "Sol Ring",
            owner="p2",
            oid="test:sol_ring:2",
        )

        actor, res = execute_creation_intent(
            engine,
            GoblinArchaeologistIntent(
                actor="p1",
                source_ref=arch.ref,
                target_ref=ring.ref,
                stack_ref=stack_ref,
            ),
        )
        self.assertEqual(actor, "p1")
        self.assertTrue(res["flipped"])
        self.assertFalse(res["won"])
        self.assertFalse(res["destroyed"])
        self.assertFalse(res["untapped"])
        self.assertTrue(res["sacrificed"])
        self.assertEqual(arch.zone, "graveyard")
        self.assertEqual(ring.zone, "battlefield")

    def test_p2_sb_114_goblin_archaeologist_fizzles_without_flipping(self) -> None:
        engine = _make_engine(self.db, seed=42)
        arch = _place_permanent(engine, self.db, GOBLIN_ARCHAEOLOGIST_NAME, owner="p1", tapped=True)
        before_flips = sum(1 for e in engine.state.events if e.code == "coin.flip")

        _actor, res = execute_creation_intent(
            engine,
            GoblinArchaeologistIntent(
                actor="p1",
                source_ref=arch.ref,
                target_ref="ref:missing_artifact",
                stack_ref="stack:arch:fizzle",
            ),
        )
        after_flips = sum(1 for e in engine.state.events if e.code == "coin.flip")
        self.assertTrue(res["fizzled"])
        self.assertFalse(res["flipped"])
        self.assertEqual(before_flips, after_flips)
        self.assertEqual(arch.zone, "battlefield")

    def test_p2_sb_114_goblin_kaboomist_upkeep_win_and_loss(self) -> None:
        stack_ref = "stack:kaboom:1"
        source_ref = "ref:test:goblin_kaboomist:1"
        key = f"p2_b3_54:goblin_kaboomist:{stack_ref}:{source_ref}"

        # Win case: creates Land Mine token, deals 0 self-damage
        win_seed = _find_seed(key, "p1", want_win=True)
        engine_win = _make_engine(self.db, seed=win_seed)
        kaboom_win = _place_permanent(
            engine_win,
            self.db,
            GOBLIN_KABOOMIST_NAME,
            owner="p1",
            oid="test:goblin_kaboomist:1",
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(GOBLIN_KABOOMIST_OP)
        prep = handler.prepare(
            {
                "op": GOBLIN_KABOOMIST_OP,
                "p2_b3_54_version": 1,
                "_actor": "p1",
                "_source_ref": kaboom_win.ref,
                "_stack_ref": stack_ref,
            },
            SimpleNamespace(actor="p1", query=engine_win),
        )
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], GoblinKaboomistUpkeepIntent)

        _actor, res_win = execute_creation_intent(engine_win, prep.preparation_intents[0])
        self.assertTrue(res_win["won"])
        self.assertEqual(res_win["self_damage"], 0)
        self.assertEqual(kaboom_win.marked_damage, 0)
        mine_win = next(c for c in engine_win.state.cards.values() if c.ref == res_win["token_ref"])
        self.assertEqual(mine_win.zone, "battlefield")
        self.assertEqual(mine_win.printed_name, "Land Mine")
        self.assertEqual(mine_win.annotations.get("oracle_text"), LAND_MINE_ABILITY_TEXT)
        self.assertEqual(mine_win.annotations.get("colors"), [])
        self.assertTrue(any(e.code == GOBLIN_KABOOMIST_EVENT for e in engine_win.state.events))

        # Loss case: creates Land Mine token, deals 2 self-damage
        loss_seed = _find_seed(key, "p1", want_win=False)
        engine_loss = _make_engine(self.db, seed=loss_seed)
        kaboom_loss = _place_permanent(
            engine_loss,
            self.db,
            GOBLIN_KABOOMIST_NAME,
            owner="p1",
            oid="test:goblin_kaboomist:1",
        )
        _actor, res_loss = execute_creation_intent(
            engine_loss,
            GoblinKaboomistUpkeepIntent(
                actor="p1",
                source_ref=kaboom_loss.ref,
                stack_ref=stack_ref,
            ),
        )
        self.assertFalse(res_loss["won"])
        self.assertEqual(res_loss["self_damage"], 2)
        self.assertEqual(kaboom_loss.marked_damage, 2)
        mine_loss = next(c for c in engine_loss.state.cards.values() if c.ref == res_loss["token_ref"])
        self.assertEqual(mine_loss.zone, "battlefield")
        self.assertEqual(mine_loss.printed_name, "Land Mine")

    def test_p2_sb_114_stack_binder(self) -> None:
        item = SimpleNamespace(controller="p1", source_ref="ref:src:1", ref="stack:1")
        bound = bind_p2_b3_54_effect(
            SimpleNamespace(),
            item,
            {"op": GOBLIN_ARCHAEOLOGIST_OP, "p2_b3_54_version": 1},
        )
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "ref:src:1")
        self.assertEqual(bound["_stack_ref"], "stack:1")
        with self.assertRaises(SemanticNodeError):
            bind_p2_b3_54_effect(
                SimpleNamespace(),
                item,
                {"op": GOBLIN_ARCHAEOLOGIST_OP, "p2_b3_54_version": 99},
            )


if __name__ == "__main__":
    unittest.main()
