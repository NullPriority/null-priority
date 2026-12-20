"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-112`` (``p2-b3-52``).

Covers 2 cards:
1. Zurzoth, Chaos Rider (``a7da9ec5-f82f-4a6d-9737-06a1556e2dd6``)
   - ``Whenever an opponent draws their first card each turn, if it's not their
     turn, you create a 1/1 red Devil creature token with "When this token dies,
     it deals 1 damage to any target."``
   - ``Whenever one or more Devils you control attack one or more players, you
     and those players each draw a card, then discard a card at random.``
2. Crooked Scales (``49c47768-fcc7-4091-b06d-d8a2bd7d1cc9``)
   - ``{4}, {T}: Flip a coin. If you win the flip, destroy target creature an
     opponent controls. If you lose the flip, destroy target creature you control
     unless you pay {3} and repeat this process.``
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
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.draw_library_zurzoth_crooked_runtime import (
    CROOKED_SCALES_NAME,
    CROOKED_SCALES_OP,
    CROOKED_SCALES_ORACLE_ID,
    DEVIL_TOKEN_ORACLE_TEXT,
    P2_B3_52_OPS,
    ZURZOTH_DEVIL_ATTACK_OP,
    ZURZOTH_DRAW_DEVIL_OP,
    ZURZOTH_NAME,
    ZURZOTH_ORACLE_ID,
    CrookedScalesFlipIntent,
    ZurzothDevilAttackIntent,
    ZurzothDevilTokenDiesIntent,
    ZurzothDrawDevilIntent,
    bind_p2_b3_52_effect,
    execute_p2_b3_52_intent,
)

_ROOT = Path(__file__).resolve().parents[1]
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_52.json"
_NEXT_OID = 900_000


def _next_oid() -> str:
    global _NEXT_OID
    _NEXT_OID += 1
    return f"test-oid-{_NEXT_OID}"


def _build_engine(
    db: CardDatabase,
    *,
    seats: tuple[str, ...] = ("A", "B", "C"),
    seed: int = 11201,
) -> CommanderEngine:
    decks = {}
    for seat in seats:
        decks[seat] = DeckDefinition(
            name=f"p2-sb-112-{seat}",
            commanders=("Zurzoth, Chaos Rider",),
            entries=(
                DeckEntry(name="Zurzoth, Chaos Rider", quantity=1, board="commander"),
                DeckEntry(name="Mountain", quantity=99, board="mainboard"),
            ),
        )
    return CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
    )


def _put_card_on_battlefield(
    engine: CommanderEngine,
    db: CardDatabase,
    owner: str,
    card_name: str,
    *,
    ref: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    rec = db.lookup(card_name)
    oid = _next_oid()
    card_ref = ref or f"test-{card_name.lower().replace(' ', '-').replace(',', '')}-{oid}"
    inst = CardInstance(
        object_id=oid,
        ref=card_ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=owner,
        zone="battlefield",
        marked_damage=0,
        annotations={
            "type_line": rec.type_line,
            **(dict(annotations) if annotations else {}),
        },
    )
    engine.state.cards[oid] = inst
    engine.state.players[owner].zones["battlefield"].append(oid)
    return inst


def _card_by_ref(engine: CommanderEngine, ref: str) -> CardInstance | None:
    return next((c for c in engine.state.cards.values() if c.ref == ref), None)


class TestP2Sb112(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_112(self) -> None:
        raw = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(len(raw["handlers"]), 2)
        names = {h["card_name"] for h in raw["handlers"]}
        self.assertEqual(names, {ZURZOTH_NAME, CROOKED_SCALES_NAME})

        # Ensure real DB oracle_ids match our runtime constants.
        zurzoth = self.db.lookup(ZURZOTH_NAME)
        crooked = self.db.lookup(CROOKED_SCALES_NAME)
        self.assertEqual(zurzoth.oracle_id, ZURZOTH_ORACLE_ID)
        self.assertEqual(crooked.oracle_id, CROOKED_SCALES_ORACLE_ID)

        # Ensure wire spec loads cleanly via loader.
        handlers = load_p2_wire_spec_handlers()
        face_names = {n for h in handlers for n in h.face_names}
        self.assertIn(ZURZOTH_NAME, face_names)
        self.assertIn(CROOKED_SCALES_NAME, face_names)

        # Ensure all 3 ops are registered in default semantic choice registry.
        registry = default_semantic_choice_registry()
        for op in P2_B3_52_OPS:
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing handler for op {op}")

    def test_zurzoth_draw_devil_creates_token_off_turn_only_p2_sb_112(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"))
        zurzoth = _put_card_on_battlefield(engine, self.db, "A", ZURZOTH_NAME)
        engine.state.active_player = "A"

        # Opponent B draws first card on A's turn -> creates 1/1 red Devil token.
        intent_ok = ZurzothDrawDevilIntent(
            actor="A",
            source_ref=zurzoth.ref,
            drawing_player="B",
            active_player="A",
            turn_draw_count=1,
        )
        actor, res = execute_p2_b3_52_intent(engine, intent_ok)
        self.assertEqual(actor, "A")
        self.assertTrue(res["created"])
        tok = _card_by_ref(engine, res["token_ref"])
        self.assertIsNotNone(tok)
        self.assertEqual(tok.controller, "A")
        self.assertEqual(tok.annotations.get("oracle_text"), DEVIL_TOKEN_ORACLE_TEXT)
        self.assertEqual(tok.annotations.get("death_damage_trigger", {}).get("amount"), 1)

        # Opponent's second draw this turn -> skipped.
        _, res_second = execute_p2_b3_52_intent(
            engine,
            ZurzothDrawDevilIntent(
                actor="A",
                source_ref=zurzoth.ref,
                drawing_player="B",
                active_player="A",
                turn_draw_count=2,
            ),
        )
        self.assertFalse(res_second["created"])
        self.assertEqual(res_second["skipped_reason"], "not_first_draw")

        # Opponent's own turn -> skipped.
        _, res_own_turn = execute_p2_b3_52_intent(
            engine,
            ZurzothDrawDevilIntent(
                actor="A",
                source_ref=zurzoth.ref,
                drawing_player="B",
                active_player="B",
                turn_draw_count=1,
            ),
        )
        self.assertFalse(res_own_turn["created"])
        self.assertEqual(res_own_turn["skipped_reason"], "own_turn")

        # Controller drawing -> skipped.
        _, res_self = execute_p2_b3_52_intent(
            engine,
            ZurzothDrawDevilIntent(
                actor="A",
                source_ref=zurzoth.ref,
                drawing_player="A",
                active_player="B",
                turn_draw_count=1,
            ),
        )
        self.assertFalse(res_self["created"])
        self.assertEqual(res_self["skipped_reason"], "not_opponent")

    def test_zurzoth_devil_token_dies_deals_1_damage_p2_sb_112(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"))
        zurzoth = _put_card_on_battlefield(engine, self.db, "A", ZURZOTH_NAME)
        opp_creature = _put_card_on_battlefield(engine, self.db, "B", "Grizzly Bears")
        life_before = int(engine.state.players["B"].life)

        _, res_player = execute_p2_b3_52_intent(
            engine,
            ZurzothDevilTokenDiesIntent(
                actor="A",
                source_ref=zurzoth.ref,
                target_ref="B",
                target_kind="player",
            ),
        )
        self.assertTrue(res_player["dealt"])
        self.assertEqual(int(engine.state.players["B"].life), life_before - 1)

        _, res_creature = execute_p2_b3_52_intent(
            engine,
            ZurzothDevilTokenDiesIntent(
                actor="A",
                source_ref=zurzoth.ref,
                target_ref=opp_creature.ref,
                target_kind="permanent",
            ),
        )
        self.assertTrue(res_creature["dealt"])
        self.assertEqual(opp_creature.marked_damage, 1)

    def test_zurzoth_devil_attack_draw_and_random_discard_p2_sb_112(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B", "C"), seed=11205)
        zurzoth = _put_card_on_battlefield(engine, self.db, "A", ZURZOTH_NAME)
        engine.state.active_player = "A"

        hand_a_before = len(engine.state.players["A"].zones["hand"])
        hand_b_before = len(engine.state.players["B"].zones["hand"])
        hand_c_before = len(engine.state.players["C"].zones["hand"])
        gy_a_before = len(engine.state.players["A"].zones["graveyard"])
        gy_b_before = len(engine.state.players["B"].zones["graveyard"])
        gy_c_before = len(engine.state.players["C"].zones["graveyard"])

        # Devils attack B (not C).
        _, res = execute_p2_b3_52_intent(
            engine,
            ZurzothDevilAttackIntent(
                actor="A",
                source_ref=zurzoth.ref,
                attacked_players=("B",),
                attacking_devil_refs=(zurzoth.ref,),
            ),
        )
        self.assertEqual(res["affected_players"], ("A", "B"))
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_a_before)
        self.assertEqual(len(engine.state.players["B"].zones["hand"]), hand_b_before)
        self.assertEqual(len(engine.state.players["C"].zones["hand"]), hand_c_before)
        self.assertEqual(len(engine.state.players["A"].zones["graveyard"]), gy_a_before + 1)
        self.assertEqual(len(engine.state.players["B"].zones["graveyard"]), gy_b_before + 1)
        self.assertEqual(len(engine.state.players["C"].zones["graveyard"]), gy_c_before)

        # Attacking a planeswalker (no attacked players) does NOT trigger draw/discard.
        _, res_pw = execute_p2_b3_52_intent(
            engine,
            ZurzothDevilAttackIntent(
                actor="A",
                source_ref=zurzoth.ref,
                attacked_players=(),
                attacking_devil_refs=(zurzoth.ref,),
            ),
        )
        self.assertEqual(res_pw["skipped_reason"], "no_players_attacked_by_devils")

    def test_crooked_scales_win_loss_and_pay_repeat_same_targets_p2_sb_112(self) -> None:
        # Case 1: Win on first flip -> destroy opponent creature.
        engine = _build_engine(self.db, seats=("A", "B"), seed=11210)
        scales = _put_card_on_battlefield(engine, self.db, "A", CROOKED_SCALES_NAME)
        own = _put_card_on_battlefield(engine, self.db, "A", "Grizzly Bears")
        opp = _put_card_on_battlefield(engine, self.db, "B", "Grizzly Bears")

        _, res_win = execute_p2_b3_52_intent(
            engine,
            CrookedScalesFlipIntent(
                actor="A",
                source_ref=scales.ref,
                opponent_creature_ref=opp.ref,
                own_creature_ref=own.ref,
                flip_results=(True,),
            ),
        )
        self.assertEqual(res_win["outcome"], "win")
        self.assertEqual(res_win["destroyed_ref"], opp.ref)
        self.assertEqual(opp.zone, "graveyard")
        self.assertEqual(own.zone, "battlefield")

        # Case 2: Lose on first flip, decline {3} -> destroy own creature.
        engine2 = _build_engine(self.db, seats=("A", "B"), seed=11211)
        scales2 = _put_card_on_battlefield(engine2, self.db, "A", CROOKED_SCALES_NAME)
        own2 = _put_card_on_battlefield(engine2, self.db, "A", "Grizzly Bears")
        opp2 = _put_card_on_battlefield(engine2, self.db, "B", "Grizzly Bears")

        _, res_loss = execute_p2_b3_52_intent(
            engine2,
            CrookedScalesFlipIntent(
                actor="A",
                source_ref=scales2.ref,
                opponent_creature_ref=opp2.ref,
                own_creature_ref=own2.ref,
                flip_results=(False,),
                pay_repeat=False,
            ),
        )
        self.assertEqual(res_loss["outcome"], "loss")
        self.assertEqual(res_loss["destroyed_ref"], own2.ref)
        self.assertEqual(own2.zone, "graveyard")
        self.assertEqual(opp2.zone, "battlefield")

        # Case 3: Lose on first flip, pay {3} and repeat with SAME targets, win second flip.
        engine3 = _build_engine(self.db, seats=("A", "B"), seed=11212)
        scales3 = _put_card_on_battlefield(engine3, self.db, "A", CROOKED_SCALES_NAME)
        own3 = _put_card_on_battlefield(engine3, self.db, "A", "Grizzly Bears")
        opp3 = _put_card_on_battlefield(engine3, self.db, "B", "Grizzly Bears")
        engine3.state.players["A"].mana_pool = {"C": 3}

        _, res_rep = execute_p2_b3_52_intent(
            engine3,
            CrookedScalesFlipIntent(
                actor="A",
                source_ref=scales3.ref,
                opponent_creature_ref=opp3.ref,
                own_creature_ref=own3.ref,
                flip_results=(False, True),
                pay_repeat_choices=(True,),
            ),
        )
        self.assertEqual(res_rep["outcome"], "win")
        self.assertEqual(res_rep["flips"], (False, True))
        self.assertEqual(res_rep["mana_paid"], 3)
        self.assertEqual(res_rep["destroyed_ref"], opp3.ref)
        self.assertEqual(opp3.zone, "graveyard")
        self.assertEqual(own3.zone, "battlefield")
        self.assertEqual(engine3.state.players["A"].mana_pool.get("C", 0), 0)

    def test_choice_handlers_and_stack_binder_p2_sb_112(self) -> None:
        registry = default_semantic_choice_registry()

        # Zurzoth draw-devil auto-continues.
        h_draw = registry.handler_for_operation(ZURZOTH_DRAW_DEVIL_OP)
        prep_draw = h_draw.prepare(
            {
                "op": ZURZOTH_DRAW_DEVIL_OP,
                "p2_b3_52_version": 1,
                "_actor": "A",
                "_source_ref": "z-1",
                "_drawing_player": "B",
                "_active_player": "A",
                "_turn_draw_count": 1,
            },
            SimpleNamespace(actor="A", query=None),
        )
        self.assertIsInstance(prep_draw.auto_continue, AutoContinue)
        self.assertEqual(len(prep_draw.preparation_intents), 1)
        self.assertIsInstance(prep_draw.preparation_intents[0], ZurzothDrawDevilIntent)

        # Zurzoth devil-attack auto-continues.
        h_atk = registry.handler_for_operation(ZURZOTH_DEVIL_ATTACK_OP)
        prep_atk = h_atk.prepare(
            {
                "op": ZURZOTH_DEVIL_ATTACK_OP,
                "p2_b3_52_version": 1,
                "_actor": "A",
                "_source_ref": "z-1",
                "_attacked_players": ("B",),
                "_attacking_devil_refs": ("z-1",),
            },
            SimpleNamespace(actor="A", query=None),
        )
        self.assertIsInstance(prep_atk.auto_continue, AutoContinue)
        self.assertIsInstance(prep_atk.preparation_intents[0], ZurzothDevilAttackIntent)

        # Crooked Scales prompts for opponent creature, own creature, and pay_repeat.
        h_scales = registry.handler_for_operation(CROOKED_SCALES_OP)
        fake_rows = [
            SimpleNamespace(ref="own-1", controller="A", type_line="Creature — Bear", annotations={}),
            SimpleNamespace(ref="opp-1", controller="B", type_line="Creature — Elf", annotations={}),
        ]
        fake_query = SimpleNamespace(objects=lambda **kw: fake_rows)
        prep_opp = h_scales.prepare(
            {
                "op": CROOKED_SCALES_OP,
                "p2_b3_52_version": 1,
                "_actor": "A",
                "_source_ref": "cs-1",
            },
            SimpleNamespace(actor="A", query=fake_query),
        )
        self.assertIsInstance(prep_opp.request.choice, ObjectChoice)
        self.assertEqual(prep_opp.request.choice.legal_refs, ("opp-1",))

        prep_pay = h_scales.prepare(
            {
                "op": CROOKED_SCALES_OP,
                "p2_b3_52_version": 1,
                "_actor": "A",
                "_source_ref": "cs-1",
                "_opponent_creature_ref": "opp-1",
                "_own_creature_ref": "own-1",
                "_flip_lost_pending_payment": True,
            },
            SimpleNamespace(actor="A", query=fake_query),
        )
        self.assertIsInstance(prep_pay.request.choice, ScalarChoice)
        self.assertEqual(prep_pay.request.choice.legal_values, ("pay", "decline"))

        # Stack effect binder binds event_details fields cleanly.
        bound = bind_p2_b3_52_effect(
            None,
            SimpleNamespace(
                controller="A",
                source_ref="z-1",
                event_details={"player": "B", "turn_draw_count": 1},
            ),
            {"op": ZURZOTH_DRAW_DEVIL_OP, "p2_b3_52_version": 1},
        )
        self.assertEqual(bound["_drawing_player"], "B")
        self.assertEqual(bound["_turn_draw_count"], 1)

        with self.assertRaises(SemanticChoiceError):
            h_draw.prepare({"op": ZURZOTH_DRAW_DEVIL_OP, "p2_b3_52_version": 99}, SimpleNamespace(actor="A"))


if __name__ == "__main__":
    unittest.main()
