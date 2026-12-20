"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-124`` (``p2-b4-04``).

Covers 2 cards:
1. Priest of the Blessed Graf (``726dbbce-cd5e-4605-aa1d-ae5ec80cc8cf``)
   - ``At the beginning of your end step, create X 1/1 white Spirit creature
     tokens with flying, where X is the number of opponents who control more
     lands than you.``
2. Promise of Bunrei (``6158ab85-a929-472c-9618-8e76d2d4b228``)
   - ``When a creature you control dies, sacrifice this enchantment. If you do,
     create four 1/1 colorless Spirit creature tokens.``
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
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
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from quorune.semantic_runtime.p2_tokens_counters_01_runtime import (
    P2_B4_04_OPS,
    PRIEST_OF_THE_BLESSED_GRAF_CAPABILITY,
    PRIEST_OF_THE_BLESSED_GRAF_EVENT,
    PRIEST_OF_THE_BLESSED_GRAF_NAME,
    PRIEST_OF_THE_BLESSED_GRAF_OP,
    PRIEST_OF_THE_BLESSED_GRAF_ORACLE_ID,
    PROMISE_OF_BUNREI_CAPABILITY,
    PROMISE_OF_BUNREI_EVENT,
    PROMISE_OF_BUNREI_NAME,
    PROMISE_OF_BUNREI_OP,
    PROMISE_OF_BUNREI_ORACLE_ID,
    PriestOfTheBlessedGrafIntent,
    PromiseOfBunreiIntent,
    bind_p2_b4_04_effect,
    execute_p2_b4_04_intent,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_04.json"

_PLAINS_ORACLE_ID = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"


def _cloned_registry_with_sb124_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (PRIEST_OF_THE_BLESSED_GRAF_CAPABILITY, PROMISE_OF_BUNREI_CAPABILITY):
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
    seed: int = 7,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB124 Test",
        (DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)),
        ("Isamaru, Hound of Konda",),
    )
    decks = {seat: deck for seat in seats}
    engine = CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
    )
    engine.capabilities = _cloned_registry_with_sb124_trusted()
    if engine.semantics is None:
        engine.semantics = SemanticRegistry()
    return engine


def _put_card_in_zone(
    engine: CommanderEngine,
    owner: str,
    zone: str,
    *,
    controller: str | None = None,
    ref: str,
    name: str,
    type_line: str,
    oracle_id: str,
) -> CardInstance:
    ctrl = controller or owner
    oid = f"obj_{ref}"
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        annotations={
            "type_line": type_line,
        },
    )
    engine.state.cards[oid] = card
    target_seat = ctrl if zone == "battlefield" else owner
    engine.state.players[target_seat].zones[zone].append(oid)
    return card


def _find_card_by_ref(engine: CommanderEngine, ref: str) -> CardInstance:
    if ref in engine.state.cards:
        return engine.state.cards[ref]
    for card in engine.state.cards.values():
        if card.ref == ref or card.object_id == ref:
            return card
    raise KeyError(f"Card with ref/object_id {ref!r} not found")


class TestP2SB124(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_handlers_registered_p2_sb_124(self) -> None:
        raw = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in raw["handlers"]}
        self.assertEqual(
            handler_ids,
            {
                "p2-b4-04-priest-of-the-blessed-graf",
                "p2-b4-04-promise-of-bunrei",
            },
        )
        for h in raw["handlers"]:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        # Verify DB oracle_ids match constants.
        priest_rec = self.db.lookup(PRIEST_OF_THE_BLESSED_GRAF_NAME)
        bunrei_rec = self.db.lookup(PROMISE_OF_BUNREI_NAME)
        self.assertEqual(priest_rec.oracle_id, PRIEST_OF_THE_BLESSED_GRAF_ORACLE_ID)
        self.assertEqual(bunrei_rec.oracle_id, PROMISE_OF_BUNREI_ORACLE_ID)

        # Verify wire spec loader sees both faces.
        loaded = load_p2_wire_spec_handlers()
        face_names = set()
        for handler in loaded:
            face_names.update(handler.face_names)
        self.assertIn(PRIEST_OF_THE_BLESSED_GRAF_NAME, face_names)
        self.assertIn(PROMISE_OF_BUNREI_NAME, face_names)

        # Verify choice handlers registered and binder binds both ops.
        registry = default_semantic_choice_registry()
        for op in P2_B4_04_OPS:
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler)
            item = StackItem(
                stack_id=f"stack_{op}",
                ref=f"S_{op}",
                label=op,
                kind="triggered_ability",
                controller="A",
                source_object_id="obj_src_perm_1",
            )
            bound = bind_p2_b4_04_effect(
                None,
                item,
                {"op": op, "p2_b4_04_version": 1, "player": "$controller"},
            )
            self.assertIsNotNone(bound)
            self.assertEqual(bound["_actor"], "A")
            self.assertEqual(bound["_source_ref"], "obj_src_perm_1")

    def test_choice_handlers_prepare_auto_continue_p2_sb_124(self) -> None:
        registry = default_semantic_choice_registry()

        for op, intent_cls in (
            (PRIEST_OF_THE_BLESSED_GRAF_OP, PriestOfTheBlessedGrafIntent),
            (PROMISE_OF_BUNREI_OP, PromiseOfBunreiIntent),
        ):
            handler = registry.handler_for_operation(op)
            prep = handler.prepare(
                {
                    "op": op,
                    "p2_b4_04_version": 1,
                    "_actor": "A",
                    "_source_ref": "src_1",
                },
                context=None,
            )
            self.assertIsInstance(prep, SemanticChoicePreparation)
            self.assertIsNone(prep.request)
            self.assertIsInstance(prep.auto_continue, AutoContinue)
            self.assertEqual(len(prep.preparation_intents), 1)
            self.assertIsInstance(prep.preparation_intents[0], intent_cls)
            self.assertEqual(prep.preparation_intents[0].actor, "A")
            self.assertEqual(prep.preparation_intents[0].source_ref, "src_1")

            with self.assertRaises(SemanticChoiceError):
                handler.prepare(
                    {"op": op, "p2_b4_04_version": 99, "_actor": "A"},
                    context=None,
                )
            with self.assertRaises(SemanticChoiceError):
                handler.prepare({"op": op, "p2_b4_04_version": 1}, context=None)

    def test_priest_of_the_blessed_graf_zero_when_not_behind_p2_sb_124(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B", "C"))
        _put_card_in_zone(
            engine, "A", "battlefield", ref="priest_a",
            name=PRIEST_OF_THE_BLESSED_GRAF_NAME,
            type_line="Creature \u2014 Human Cleric",
            oracle_id=PRIEST_OF_THE_BLESSED_GRAF_ORACLE_ID,
        )
        for i in range(3):
            _put_card_in_zone(
                engine, "A", "battlefield", ref=f"land_a_{i}",
                name="Plains", type_line="Basic Land \u2014 Plains",
                oracle_id=_PLAINS_ORACLE_ID,
            )
        for i in range(3):
            _put_card_in_zone(
                engine, "B", "battlefield", ref=f"land_b_{i}",
                name="Plains", type_line="Basic Land \u2014 Plains",
                oracle_id=_PLAINS_ORACLE_ID,
            )
        _put_card_in_zone(
            engine, "C", "battlefield", ref="land_c_0",
            name="Plains", type_line="Basic Land \u2014 Plains",
            oracle_id=_PLAINS_ORACLE_ID,
        )

        actor, result = execute_p2_b4_04_intent(
            engine,
            PriestOfTheBlessedGrafIntent(actor="A", source_ref="priest_a"),
        )
        self.assertEqual(actor, "A")
        self.assertEqual(result["your_land_count"], 3)
        self.assertEqual(result["opponents_with_more_lands"], 0)
        self.assertEqual(result["tokens_created"], ())
        self.assertTrue(
            any(e.code == PRIEST_OF_THE_BLESSED_GRAF_EVENT for e in engine.state.events)
        )

    def test_priest_of_the_blessed_graf_multiplayer_and_eliminated_p2_sb_124(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B", "C", "D"))
        _put_card_in_zone(
            engine, "A", "battlefield", ref="priest_a",
            name=PRIEST_OF_THE_BLESSED_GRAF_NAME,
            type_line="Creature \u2014 Human Cleric",
            oracle_id=PRIEST_OF_THE_BLESSED_GRAF_ORACLE_ID,
        )
        # A: 2 lands, B: 4 lands (ahead), C: 2 lands (tied), D: 5 lands (eliminated)
        for i in range(2):
            _put_card_in_zone(
                engine, "A", "battlefield", ref=f"land_a_{i}",
                name="Plains", type_line="Basic Land \u2014 Plains",
                oracle_id=_PLAINS_ORACLE_ID,
            )
        for i in range(4):
            _put_card_in_zone(
                engine, "B", "battlefield", ref=f"land_b_{i}",
                name="Plains", type_line="Basic Land \u2014 Plains",
                oracle_id=_PLAINS_ORACLE_ID,
            )
        for i in range(2):
            _put_card_in_zone(
                engine, "C", "battlefield", ref=f"land_c_{i}",
                name="Plains", type_line="Basic Land \u2014 Plains",
                oracle_id=_PLAINS_ORACLE_ID,
            )
        for i in range(5):
            _put_card_in_zone(
                engine, "D", "battlefield", ref=f"land_d_{i}",
                name="Plains", type_line="Basic Land \u2014 Plains",
                oracle_id=_PLAINS_ORACLE_ID,
            )
        engine.state.players["D"].in_game = False

        actor, result = execute_p2_b4_04_intent(
            engine,
            PriestOfTheBlessedGrafIntent(actor="A", source_ref="priest_a"),
        )
        self.assertEqual(actor, "A")
        self.assertEqual(result["your_land_count"], 2)
        self.assertEqual(result["opponents_with_more_lands"], 1)
        self.assertEqual(len(result["tokens_created"]), 1)

        tok = _find_card_by_ref(engine, result["tokens_created"][0])
        self.assertEqual(tok.printed_name, "Spirit")
        self.assertEqual(tok.controller, "A")
        self.assertEqual(tok.zone, "battlefield")
        self.assertTrue(tok.is_token)
        tok_chars = engine._effective_card_data(tok)
        self.assertEqual(tok_chars.get("colors"), ["W"])
        self.assertEqual(str(tok_chars.get("power")), "1")
        self.assertEqual(str(tok_chars.get("toughness")), "1")
        kws = [k.lower() for k in (tok_chars.get("keywords") or ())]
        self.assertIn("flying", kws)

    def test_promise_of_bunrei_sacrifices_and_creates_four_colorless_spirits_p2_sb_124(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"))
        bunrei = _put_card_in_zone(
            engine, "A", "battlefield", ref="bunrei_a",
            name=PROMISE_OF_BUNREI_NAME,
            type_line="Enchantment",
            oracle_id=PROMISE_OF_BUNREI_ORACLE_ID,
        )

        # First trigger sacrifices Promise of Bunrei and creates 4 Spirits.
        actor, result = execute_p2_b4_04_intent(
            engine,
            PromiseOfBunreiIntent(actor="A", source_ref="bunrei_a"),
        )
        self.assertEqual(actor, "A")
        self.assertTrue(result["sacrificed"])
        self.assertEqual(len(result["tokens_created"]), 4)
        self.assertEqual(bunrei.zone, "graveyard")
        self.assertIn(bunrei.object_id, engine.state.players["A"].zones["graveyard"])
        self.assertNotIn(bunrei.object_id, engine.state.players["A"].zones["battlefield"])

        for tok_ref in result["tokens_created"]:
            tok = _find_card_by_ref(engine, tok_ref)
            self.assertEqual(tok.printed_name, "Spirit")
            self.assertEqual(tok.controller, "A")
            self.assertEqual(tok.zone, "battlefield")
            self.assertTrue(tok.is_token)
            tok_chars = engine._effective_card_data(tok)
            self.assertEqual(tok_chars.get("colors") or [], [])
            self.assertEqual(str(tok_chars.get("power")), "1")
            self.assertEqual(str(tok_chars.get("toughness")), "1")
            kws = [k.lower() for k in (tok_chars.get("keywords") or ())]
            self.assertNotIn("flying", kws)

        self.assertTrue(
            any(e.code == PROMISE_OF_BUNREI_EVENT for e in engine.state.events)
        )

        # Second stacked trigger sees Promise of Bunrei already gone: creates 0 tokens.
        actor2, result2 = execute_p2_b4_04_intent(
            engine,
            PromiseOfBunreiIntent(actor="A", source_ref="bunrei_a"),
        )
        self.assertEqual(actor2, "A")
        self.assertFalse(result2["sacrificed"])
        self.assertEqual(result2["tokens_created"], ())

    def test_promise_of_bunrei_wrong_controller_does_not_sacrifice_p2_sb_124(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"))
        bunrei = _put_card_in_zone(
            engine, "A", "battlefield", controller="B", ref="bunrei_b",
            name=PROMISE_OF_BUNREI_NAME,
            type_line="Enchantment",
            oracle_id=PROMISE_OF_BUNREI_ORACLE_ID,
        )

        actor, result = execute_p2_b4_04_intent(
            engine,
            PromiseOfBunreiIntent(actor="A", source_ref="bunrei_b"),
        )
        self.assertEqual(actor, "A")
        self.assertFalse(result["sacrificed"])
        self.assertEqual(result["tokens_created"], ())
        self.assertEqual(bunrei.zone, "battlefield")


if __name__ == "__main__":
    unittest.main()
