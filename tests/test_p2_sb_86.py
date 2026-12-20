"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b3-26`` (``p2-sb-86``).

Covers 2 single-card bundles:
1. Phyresis Outbreak (``47148b5d-3850-4614-822e-6ef2755996f8``, ``{2}{B}``)
   - Each opponent gets a poison counter.
   - Then each creature your opponents control gets -1/-1 until end of turn
     for each poison counter its controller has (including prior poison).
   - Leaves the caster and the caster's creatures untouched.
   - Locked at resolution (CR 611.2c) and expires at end-of-turn cleanup.
2. Cruel Revival (``836d074a-8888-42a0-8dce-11ffce00d2f5``, ``{4}{B}``)
   - Destroy target non-Zombie creature. It can't be regenerated.
   - Return up to one target Zombie card from your graveyard to your hand.
   - Respects CR 608.2b partial legality and regeneration prohibition.
   - Choice handler offers only controller's graveyard Zombie cards (0..1).
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.context import SemanticChoiceContext
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, SemanticChoiceError
from quorune.semantic_choices.damage_removal_phyresis_cruel_choices import CruelRevivalZombieChoiceHandler
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.damage_removal_07_runtime import (
    CRUEL_REVIVAL_NAME,
    CRUEL_REVIVAL_OP,
    CRUEL_REVIVAL_ORACLE_ID,
    P2_B3_26_INTENT_TYPES,
    P2_B3_26_OPS,
    PHYRESIS_OUTBREAK_NAME,
    PHYRESIS_OUTBREAK_OP,
    PHYRESIS_OUTBREAK_ORACLE_ID,
    CruelRevivalIntent,
    PhyresisOutbreakIntent,
    bind_p2_b3_26_effect,
    execute_p2_b3_26_intent,
)

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_26.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_86.json"


def _make_deck(name: str, commander_name: str, fill_name: str) -> DeckDefinition:
    return DeckDefinition(
        name,
        [DeckEntry(commander_name, 1, "commander"), DeckEntry(fill_name, 40)],
        [commander_name],
    )


def _make_3p_engine(card_db: CardDatabase) -> CommanderEngine:
    decks = {
        "A": _make_deck("A", "Isamaru, Hound of Konda", "Swamp"),
        "B": _make_deck("B", "Isamaru, Hound of Konda", "Plains"),
        "C": _make_deck("C", "Isamaru, Hound of Konda", "Forest"),
    }
    config = GameConfig(seed=86)
    return CommanderEngine.create(card_db, decks, first_player="A", config=config)


def _put_card(
    engine: CommanderEngine,
    owner: str,
    name: str,
    *,
    zone: str = "battlefield",
    controller: str | None = None,
) -> CardInstance:
    rec = engine.card_db.lookup(name)
    ref = engine._next_ref("C")
    oid = engine._stable_runtime_id("card", ref)
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
        known_to=list(engine.seats),
        revealed_to=[],
    )
    engine.state.cards[oid] = card
    engine.state.players[owner].zones[zone].append(oid)
    return card


def _make_stack_item(
    engine: CommanderEngine,
    controller: str,
    label: str,
    *,
    targets: tuple[str, ...] = (),
    source_object_id: str | None = None,
) -> StackItem:
    ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="spell",
        controller=controller,
        label=label,
        visibility=list(engine.seats),
        targets=list(targets),
        source_object_id=source_object_id,
        card_object_id=source_object_id,
        context={"currently_resolving": True},
    )
    engine.state.stack.append(item)
    return item


def _effective_pt(engine: CommanderEngine, card: CardInstance) -> tuple[int, int]:
    result = engine._public_object_query_result(card, _maximum_layer=None)
    return int(result.effective_power), int(result.effective_toughness)


class P2Sb86WireSpecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registration_p2_sb_86(self) -> None:
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in spec["handlers"]}
        self.assertEqual(
            handler_ids,
            {"p2-b3-26-phyresis-outbreak", "p2-b3-26-cruel-revival"},
        )
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = discover_p2_face_handlers()
        all_faces = {f.casefold() for h in registry for f in h.face_names}
        self.assertIn(PHYRESIS_OUTBREAK_NAME.casefold(), all_faces)
        self.assertIn(CRUEL_REVIVAL_NAME.casefold(), all_faces)

        for intent_cls in P2_B3_26_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        registry_choices = default_semantic_choice_registry()
        self.assertIsInstance(
            registry_choices.handler_for_operation(CRUEL_REVIVAL_OP),
            CruelRevivalZombieChoiceHandler,
        )

        # Verify oracle compilation hits the declarative wire spec nodes.
        po_rec = self.card_db.lookup(PHYRESIS_OUTBREAK_NAME)
        self.assertEqual(po_rec.oracle_id, PHYRESIS_OUTBREAK_ORACLE_ID)
        po_ir = compile_oracle_card(po_rec)
        po_nodes = [n for face in po_ir.faces for n in face.nodes]
        self.assertEqual(len(po_nodes), 1)
        self.assertEqual(po_nodes[0].effects[0]["op"], PHYRESIS_OUTBREAK_OP)

        cr_rec = self.card_db.lookup(CRUEL_REVIVAL_NAME)
        self.assertEqual(cr_rec.oracle_id, CRUEL_REVIVAL_ORACLE_ID)
        cr_ir = compile_oracle_card(cr_rec)
        cr_nodes = [n for face in cr_ir.faces for n in face.nodes]
        self.assertEqual(len(cr_nodes), 1)
        self.assertEqual(cr_nodes[0].effects[0]["op"], CRUEL_REVIVAL_OP)

    def test_cap_fragment_no_test_modules_p2_sb_86(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("gitignored local cap fragment not present in this checkout")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertNotIn("test_modules", frag)
        cap_ids = {c["id"] for c in frag["capabilities"]}
        self.assertIn("spell.phyresis_outbreak.poison_and_minus_pt", cap_ids)
        self.assertIn("spell.cruel_revival.destroy_non_zombie_return_zombie", cap_ids)


class P2Sb86PhyresisOutbreakTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_poison_then_minus_pt_and_cleanup_p2_sb_86(self) -> None:
        engine = _make_3p_engine(self.card_db)
        # Pre-existing poison on B.
        engine.state.players["B"].poison = 2
        engine.state.players["C"].poison = 0

        a_creature = _put_card(engine, "A", "Hill Giant")  # 3/3
        b_creature = _put_card(engine, "B", "Craw Wurm")  # 6/4
        c_creature = _put_card(engine, "C", "Hill Giant")  # 3/3

        item = _make_stack_item(engine, "A", PHYRESIS_OUTBREAK_NAME)
        intent = bind_p2_b3_26_effect(engine, item, {"op": PHYRESIS_OUTBREAK_OP})
        self.assertIsInstance(intent, PhyresisOutbreakIntent)

        result = execute_creation_intent(engine, intent)
        self.assertEqual(engine.state.players["A"].poison, 0)
        self.assertEqual(engine.state.players["B"].poison, 3)
        self.assertEqual(engine.state.players["C"].poison, 1)
        self.assertEqual(result["poison_counts"], {"B": 3, "C": 1})

        # Caster's creature is untouched.
        self.assertEqual(_effective_pt(engine, a_creature), (3, 3))
        # Opponent B has 3 poison -> -3/-3.
        self.assertEqual(_effective_pt(engine, b_creature), (3, 1))
        # Opponent C has 1 poison -> -1/-1.
        self.assertEqual(_effective_pt(engine, c_creature), (2, 2))

        # Late creature entering after resolution is NOT affected (CR 611.2c).
        late_b = _put_card(engine, "B", "Hill Giant")
        self.assertEqual(_effective_pt(engine, late_b), (3, 3))

        # End-of-turn cleanup removes the temporary -N/-N effects.
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertEqual(_effective_pt(engine, b_creature), (6, 4))
        self.assertEqual(_effective_pt(engine, c_creature), (3, 3))


class P2Sb86CruelRevivalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_destroy_non_zombie_no_regen_and_return_zombie_p2_sb_86(self) -> None:
        engine = _make_3p_engine(self.card_db)
        target_creature = _put_card(engine, "B", "Grizzly Bears")
        # Give target a regeneration shield; Cruel Revival must ignore it.
        target_creature.regeneration_shields = 1

        zombie = _put_card(engine, "A", "Walking Corpse", zone="graveyard")

        item = _make_stack_item(
            engine,
            "A",
            CRUEL_REVIVAL_NAME,
            targets=(target_creature.ref, zombie.ref),
        )
        intent = bind_p2_b3_26_effect(engine, item, {"op": CRUEL_REVIVAL_OP})
        self.assertIsInstance(intent, CruelRevivalIntent)

        result = execute_p2_b3_26_intent(engine, intent)
        self.assertTrue(result["creature_legal"])
        self.assertTrue(result["zombie_legal"])
        self.assertEqual(target_creature.zone, "graveyard")
        self.assertEqual(zombie.zone, "hand")
        self.assertEqual(result["returned"], zombie.ref)

    def test_partial_legality_cr_608_2b_p2_sb_86(self) -> None:
        engine = _make_3p_engine(self.card_db)
        # Target 0 is a Zombie -> illegal!
        zombie_on_bf = _put_card(engine, "B", "Walking Corpse", zone="battlefield")
        zombie_in_gy = _put_card(engine, "A", "Walking Corpse", zone="graveyard")

        item = _make_stack_item(
            engine,
            "A",
            CRUEL_REVIVAL_NAME,
            targets=(zombie_on_bf.ref, zombie_in_gy.ref),
        )
        intent = bind_p2_b3_26_effect(engine, item, {"op": CRUEL_REVIVAL_OP})
        result = execute_p2_b3_26_intent(engine, intent)
        self.assertFalse(result["creature_legal"])
        self.assertTrue(result["zombie_legal"])
        self.assertEqual(zombie_on_bf.zone, "battlefield")
        self.assertEqual(zombie_in_gy.zone, "hand")

        # Both illegal -> skipped.
        item2 = _make_stack_item(
            engine,
            "A",
            CRUEL_REVIVAL_NAME,
            targets=(zombie_on_bf.ref, zombie_in_gy.ref),
        )
        intent2 = bind_p2_b3_26_effect(engine, item2, {"op": CRUEL_REVIVAL_OP})
        result2 = execute_p2_b3_26_intent(engine, intent2)
        self.assertEqual(result2["skipped"], "all_targets_illegal")

    def test_zombie_graveyard_choice_handler_p2_sb_86(self) -> None:
        engine = _make_3p_engine(self.card_db)
        opp_creature = _put_card(engine, "B", "Grizzly Bears")
        own_zombie = _put_card(engine, "A", "Walking Corpse", zone="graveyard")
        own_non_zombie = _put_card(engine, "A", "Grizzly Bears", zone="graveyard")
        opp_zombie = _put_card(engine, "B", "Walking Corpse", zone="graveyard")

        class _Obj:
            def __init__(self, card: CardInstance, type_line: str) -> None:
                self.ref = card.ref
                self.owner = card.owner
                self.type_line = type_line
                self.subtypes = ("Zombie",) if "Zombie" in type_line else ("Bear",)

        class _Query:
            def __init__(self, objs):
                self._objs = objs

            def objects(self, zones=()):
                return list(self._objs)

        objs = [
            _Obj(own_zombie, "Creature — Zombie"),
            _Obj(own_non_zombie, "Creature — Bear"),
            _Obj(opp_zombie, "Creature — Zombie"),
        ]
        effect = {
            "op": CRUEL_REVIVAL_OP,
            "target_creature_ref": opp_creature.ref,
        }
        ctx = SemanticChoiceContext(
            actor="A",
            stack_ref="S1",
            stack_controller="A",
            stack_label=CRUEL_REVIVAL_NAME,
            source_ref=None,
            card_ref=None,
            semantic_program_id="test",
            semantic_program_version=1,
            query=_Query(objs),
        )
        handler = CruelRevivalZombieChoiceHandler()
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        choice = prep.request.choice
        self.assertIsInstance(choice, ObjectChoice)
        self.assertEqual(choice.minimum, 0)
        self.assertEqual(choice.maximum, 1)
        self.assertEqual(choice.legal_refs, (own_zombie.ref,))

        # Choosing the legal Zombie returns intent with it.
        app = handler.complete(effect, {"objects": [own_zombie.ref]}, ctx)
        self.assertEqual(app.intents[0].target_zombie_ref, own_zombie.ref)

        # Choosing empty (up to one) is legal.
        app_none = handler.complete(effect, {"objects": []}, ctx)
        self.assertIsNone(app_none.intents[0].target_zombie_ref)

        # Choosing an opponent's Zombie or non-Zombie is rejected.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, {"objects": [opp_zombie.ref]}, ctx)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, {"objects": [own_non_zombie.ref]}, ctx)


if __name__ == "__main__":
    unittest.main()
