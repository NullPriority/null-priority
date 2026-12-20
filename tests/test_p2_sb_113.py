"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-113`` (``p2-b3-53``).

Covers 2 cards:
1. Fiery Gambit (``78497c54-7179-41b7-9454-7b915fd96cd5``)
   - ``Flip a coin until you lose a flip or choose to stop flipping. If you lose
     a flip, Fiery Gambit has no effect. If you win one or more flips, Fiery
     Gambit deals 3 damage to target creature. If you win two or more flips,
     Fiery Gambit deals 6 damage to each opponent. If you win three or more
     flips, draw nine cards and untap all lands you control.``
2. Frenetic Sliver (``b1af4207-e546-4bde-950b-3234dfffe278``)
   - ``All Slivers have "{0}: If this permanent is on the battlefield, flip a
     coin. If you win the flip, exile this permanent and return it to the
     battlefield under its owner's control at the beginning of the next end
     step. If you lose the flip, sacrifice it."``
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
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, ScalarChoice, SemanticChoiceError
from quorune.semantic_runtime.static_control_fiery_frenetic_runtime import (
    FIERY_GAMBIT_CREATURE_DAMAGE,
    FIERY_GAMBIT_DECISIONS,
    FIERY_GAMBIT_DRAW_COUNT,
    FIERY_GAMBIT_EVENT,
    FIERY_GAMBIT_NAME,
    FIERY_GAMBIT_OP,
    FIERY_GAMBIT_OPPONENT_DAMAGE,
    FIERY_GAMBIT_ORACLE_ID,
    FRENETIC_SLIVER_ACTIVATE_OP,
    FRENETIC_SLIVER_DELAYED_RETURN_KEY,
    FRENETIC_SLIVER_GRANT_EVENT,
    FRENETIC_SLIVER_GRANT_OP,
    FRENETIC_SLIVER_GRANT_TEXT,
    FRENETIC_SLIVER_NAME,
    FRENETIC_SLIVER_ORACLE_ID,
    FRENETIC_SLIVER_RESOLVED_EVENT,
    FRENETIC_SLIVER_RETURNED_EVENT,
    P2_B3_53_OPS,
    FieryGambitIntent,
    FreneticSliverActivateIntent,
    FreneticSliverGrantIntent,
    bind_p2_b3_53_effect,
    execute_p2_b3_53_intent,
    fiery_gambit_flip,
    frenetic_sliver_flip,
    is_frenetic_sliver_ability_available,
    resolve_frenetic_sliver_end_step_returns,
)

_ROOT = Path(__file__).resolve().parents[1]
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_53.json"


def _build_engine(db: CardDatabase, *, seed: int = 113) -> CommanderEngine:
    commander_card = db.lookup("Denry Klin, Editor in Chief")
    filler_card = db.lookup("Mountain")
    decks = {}
    for seat in ("A", "B", "C"):
        decks[seat] = DeckDefinition(
            name=f"p2-sb-113-{seat}",
            commanders=(commander_card.name,),
            entries=(
                DeckEntry(commander_card.name, 1, "commander"),
                DeckEntry(filler_card.name, 99, "mainboard"),
            ),
        )
    return CommanderEngine.create(
        db,
        decks,
        first_player="A",
        config=GameConfig(seed=seed),
    )


def _add_card(
    engine: CommanderEngine,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "",
    tapped: bool = False,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=owner,
        controller=ctrl,
        zone=zone,
    )
    card.tapped = tapped
    card.annotations = {"type_line": type_line} if type_line else {}
    engine.state.cards[card.object_id] = card
    engine.state.players[ctrl].zones.setdefault(zone, []).append(card.object_id)
    return card


def _find_seed_for_fiery_gambit(
    actor: str, source_ref: str, desired: tuple[bool, ...]
) -> int:
    for seed in range(1, 5000):
        if all(
            fiery_gambit_flip(seed=seed, actor=actor, source_ref=source_ref, flip_index=i) == want
            for i, want in enumerate(desired)
        ):
            return seed
    raise AssertionError(f"Could not find seed matching {desired!r}")


def _find_seed_for_frenetic_sliver(
    actor: str, source_ref: str, activation_key: str, desired: bool
) -> int:
    for seed in range(1, 5000):
        if frenetic_sliver_flip(
            seed=seed, actor=actor, source_ref=source_ref, activation_key=activation_key
        ) is desired:
            return seed
    raise AssertionError(f"Could not find seed matching {desired!r}")


class TestP2Sb113(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_choice_registry_p2_sb_113(self) -> None:
        raw_text = _WIRE_SPEC_PATH.read_text(encoding="utf-8")
        raw = json.loads(raw_text)
        self.assertEqual(raw["schema_version"], 1)
        self.assertNotIn("oracle_id", raw_text)
        self.assertNotIn("oracle_text_hash", raw_text)

        handlers = load_p2_wire_spec_handlers()
        covered_faces = {fn for h in handlers for fn in h.face_names}
        self.assertIn(FIERY_GAMBIT_NAME, covered_faces)
        self.assertIn(FRENETIC_SLIVER_NAME, covered_faces)

        reg = default_semantic_choice_registry()
        ops = set(reg.operations)
        for op in P2_B3_53_OPS:
            self.assertIn(op, ops)

        # Verify real DB oracle_ids match runtime constants.
        self.assertEqual(self.db.lookup(FIERY_GAMBIT_NAME).oracle_id, FIERY_GAMBIT_ORACLE_ID)
        self.assertEqual(self.db.lookup(FRENETIC_SLIVER_NAME).oracle_id, FRENETIC_SLIVER_ORACLE_ID)

    def test_fiery_gambit_lose_first_flip_no_effect_p2_sb_113(self) -> None:
        seed = _find_seed_for_fiery_gambit("A", "fg-lose", (False,))
        engine = _build_engine(self.db, seed=seed)
        target = _add_card(
            engine,
            object_id="obj-bear-1",
            ref="bear-1",
            oracle_id=self.db.lookup("Grizzly Bears").oracle_id,
            printed_name="Grizzly Bears",
            owner="B",
            type_line="Creature — Bear",
        )
        life_b_before = engine.state.players["B"].life
        life_c_before = engine.state.players["C"].life

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(FIERY_GAMBIT_OP)
        effect = {
            "op": FIERY_GAMBIT_OP,
            "p2_b3_53_version": 1,
            "_actor": "A",
            "_source_ref": "fg-lose",
            "_target_creature_ref": target.ref,
            "_seed": seed,
        }
        prep = handler.prepare(effect, SimpleNamespace(actor="A", state=engine.state))
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        intent = prep.preparation_intents[0]
        self.assertIsInstance(intent, FieryGambitIntent)
        self.assertTrue(intent.lost)
        self.assertEqual(intent.wins, 0)

        actor, res = execute_p2_b3_53_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertFalse(res["effect_applied"])
        self.assertEqual(target.marked_damage, 0)
        self.assertEqual(engine.state.players["B"].life, life_b_before)
        self.assertEqual(engine.state.players["C"].life, life_c_before)
        self.assertTrue(any(e.code == FIERY_GAMBIT_EVENT for e in engine.state.events))

    def test_fiery_gambit_one_and_two_wins_stop_p2_sb_113(self) -> None:
        # Win 1, stop -> 3 damage to target creature only.
        seed_one = _find_seed_for_fiery_gambit("A", "fg-1", (True,))
        engine = _build_engine(self.db, seed=seed_one)
        target = _add_card(
            engine,
            object_id="obj-target-1",
            ref="target-1",
            oracle_id=self.db.lookup("Grizzly Bears").oracle_id,
            printed_name="Grizzly Bears",
            owner="B",
            type_line="Creature — Bear",
        )
        life_b_before = engine.state.players["B"].life
        life_c_before = engine.state.players["C"].life
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(FIERY_GAMBIT_OP)
        effect = {
            "op": FIERY_GAMBIT_OP,
            "p2_b3_53_version": 1,
            "_actor": "A",
            "_source_ref": "fg-1",
            "_target_creature_ref": target.ref,
            "_seed": seed_one,
        }
        prep = handler.prepare(effect, SimpleNamespace(actor="A", state=engine.state))
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(prep.request.choice.legal_values, FIERY_GAMBIT_DECISIONS)

        cont = SimpleNamespace(effect=prep.continuation_effect)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"flip_decision": "reroll"}, None)

        comp = handler.complete(cont, {"flip_decision": "stop"}, None)
        self.assertEqual(len(comp.intents), 1)
        _, res = execute_p2_b3_53_intent(engine, comp.intents[0])
        self.assertEqual(res["wins"], 1)
        self.assertEqual(res["creature_damage"], FIERY_GAMBIT_CREATURE_DAMAGE)
        self.assertEqual(target.marked_damage, FIERY_GAMBIT_CREATURE_DAMAGE)
        self.assertEqual(engine.state.players["B"].life, life_b_before)
        self.assertEqual(engine.state.players["C"].life, life_c_before)

        # Win 2, stop -> 3 damage to creature + 6 damage to each opponent.
        seed_two = _find_seed_for_fiery_gambit("A", "fg-2", (True, True))
        engine2 = _build_engine(self.db, seed=seed_two)
        target2 = _add_card(
            engine2,
            object_id="obj-target-2",
            ref="target-2",
            oracle_id=self.db.lookup("Grizzly Bears").oracle_id,
            printed_name="Grizzly Bears",
            owner="B",
            type_line="Creature — Bear",
        )
        life_b_before2 = engine2.state.players["B"].life
        life_c_before2 = engine2.state.players["C"].life
        effect2 = {
            "op": FIERY_GAMBIT_OP,
            "p2_b3_53_version": 1,
            "_actor": "A",
            "_source_ref": "fg-2",
            "_target_creature_ref": target2.ref,
            "_seed": seed_two,
        }
        p1 = handler.prepare(effect2, SimpleNamespace(actor="A", state=engine2.state))
        c1 = handler.complete(SimpleNamespace(effect=p1.continuation_effect), {"flip_decision": "flip"}, None)
        self.assertEqual(len(c1.prepend_effects), 1)
        p2 = handler.prepare(c1.prepend_effects[0], SimpleNamespace(actor="A", state=engine2.state))
        c2 = handler.complete(SimpleNamespace(effect=p2.continuation_effect), {"flip_decision": "stop"}, None)
        _, res2 = execute_p2_b3_53_intent(engine2, c2.intents[0])
        self.assertEqual(res2["wins"], 2)
        self.assertEqual(res2["creature_damage"], FIERY_GAMBIT_CREATURE_DAMAGE)
        self.assertEqual(engine2.state.players["B"].life, life_b_before2 - FIERY_GAMBIT_OPPONENT_DAMAGE)
        self.assertEqual(engine2.state.players["C"].life, life_c_before2 - FIERY_GAMBIT_OPPONENT_DAMAGE)
        self.assertEqual(res2["cards_drawn"], 0)

    def test_fiery_gambit_three_wins_draws_nine_and_untaps_lands_p2_sb_113(self) -> None:
        seed = _find_seed_for_fiery_gambit("A", "fg-3", (True, True, True))
        engine = _build_engine(self.db, seed=seed)
        target = _add_card(
            engine,
            object_id="obj-target-3",
            ref="target-3",
            oracle_id=self.db.lookup("Grizzly Bears").oracle_id,
            printed_name="Grizzly Bears",
            owner="B",
            type_line="Creature — Bear",
        )
        mtn_oid = self.db.lookup("Mountain").oracle_id
        land1 = _add_card(
            engine,
            object_id="obj-land-1",
            ref="land-1",
            oracle_id=mtn_oid,
            printed_name="Mountain",
            owner="A",
            type_line="Basic Land — Mountain",
            tapped=True,
        )
        land2 = _add_card(
            engine,
            object_id="obj-land-2",
            ref="land-2",
            oracle_id=mtn_oid,
            printed_name="Mountain",
            owner="A",
            type_line="Basic Land — Mountain",
            tapped=True,
        )
        opp_land = _add_card(
            engine,
            object_id="obj-land-b",
            ref="land-b",
            oracle_id=mtn_oid,
            printed_name="Mountain",
            owner="B",
            type_line="Basic Land — Mountain",
            tapped=True,
        )
        hand_before = len(engine.state.players["A"].zones["hand"])
        life_b_before = engine.state.players["B"].life
        life_c_before = engine.state.players["C"].life

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(FIERY_GAMBIT_OP)
        effect = {
            "op": FIERY_GAMBIT_OP,
            "p2_b3_53_version": 1,
            "_actor": "A",
            "_source_ref": "fg-3",
            "_target_creature_ref": target.ref,
            "_seed": seed,
        }
        cur_effect = effect
        for idx in range(3):
            prep = handler.prepare(cur_effect, SimpleNamespace(actor="A", state=engine.state))
            self.assertIsNotNone(prep.request)
            decision = "flip" if idx < 2 else "stop"
            comp = handler.complete(
                SimpleNamespace(effect=prep.continuation_effect),
                {"flip_decision": decision},
                None,
            )
            if idx < 2:
                cur_effect = comp.prepend_effects[0]
            else:
                _, res = execute_p2_b3_53_intent(engine, comp.intents[0])

        self.assertEqual(res["wins"], 3)
        self.assertEqual(res["creature_damage"], FIERY_GAMBIT_CREATURE_DAMAGE)
        self.assertEqual(engine.state.players["B"].life, life_b_before - FIERY_GAMBIT_OPPONENT_DAMAGE)
        self.assertEqual(engine.state.players["C"].life, life_c_before - FIERY_GAMBIT_OPPONENT_DAMAGE)
        self.assertEqual(res["cards_drawn"], FIERY_GAMBIT_DRAW_COUNT)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + FIERY_GAMBIT_DRAW_COUNT)
        self.assertFalse(land1.tapped)
        self.assertFalse(land2.tapped)
        self.assertTrue(opp_land.tapped)
        self.assertEqual(res["lands_untapped"], 2)

    def test_frenetic_sliver_grant_and_win_exile_return_under_owner_p2_sb_113(self) -> None:
        win_seed = _find_seed_for_frenetic_sliver("B", "sliver-b", "act-win", True)
        engine = _build_engine(self.db, seed=win_seed)
        frenetic = _add_card(
            engine,
            object_id="obj-frenetic",
            ref="frenetic-1",
            oracle_id=FRENETIC_SLIVER_ORACLE_ID,
            printed_name=FRENETIC_SLIVER_NAME,
            owner="A",
            type_line="Creature — Sliver",
        )
        # Opponent's Sliver controlled by B but owned by C -> must return under C's control!
        other_sliver = _add_card(
            engine,
            object_id="obj-sliver-b",
            ref="sliver-b",
            oracle_id=FRENETIC_SLIVER_ORACLE_ID,
            printed_name="Muscle Sliver",
            owner="C",
            controller="B",
            type_line="Creature — Sliver",
        )
        non_sliver = _add_card(
            engine,
            object_id="obj-bear",
            ref="bear-x",
            oracle_id=self.db.lookup("Grizzly Bears").oracle_id,
            printed_name="Grizzly Bears",
            owner="A",
            type_line="Creature — Bear",
        )

        self.assertTrue(is_frenetic_sliver_ability_available(engine, frenetic))
        self.assertTrue(is_frenetic_sliver_ability_available(engine, other_sliver))
        self.assertFalse(is_frenetic_sliver_ability_available(engine, non_sliver))

        reg = default_semantic_choice_registry()
        grant_handler = reg.handler_for_operation(FRENETIC_SLIVER_GRANT_OP)
        grant_prep = grant_handler.prepare(
            {"op": FRENETIC_SLIVER_GRANT_OP, "p2_b3_53_version": 1, "_actor": "A", "_source_ref": frenetic.ref},
            SimpleNamespace(actor="A", state=engine.state),
        )
        self.assertIsInstance(grant_prep.auto_continue, AutoContinue)
        self.assertIsInstance(grant_prep.preparation_intents[0], FreneticSliverGrantIntent)
        _, grant_res = execute_p2_b3_53_intent(engine, grant_prep.preparation_intents[0])
        self.assertIn(frenetic.ref, grant_res["granted_refs"])
        self.assertIn(other_sliver.ref, grant_res["granted_refs"])
        self.assertNotIn(non_sliver.ref, grant_res["granted_refs"])
        self.assertIn(FRENETIC_SLIVER_GRANT_TEXT, other_sliver.annotations["granted_activated_abilities"])
        self.assertTrue(any(e.code == FRENETIC_SLIVER_GRANT_EVENT for e in engine.state.events))

        act_handler = reg.handler_for_operation(FRENETIC_SLIVER_ACTIVATE_OP)
        act_prep = act_handler.prepare(
            {
                "op": FRENETIC_SLIVER_ACTIVATE_OP,
                "p2_b3_53_version": 1,
                "_actor": "B",
                "_source_ref": other_sliver.ref,
                "_activation_key": "act-win",
                "_seed": win_seed,
            },
            SimpleNamespace(actor="B", state=engine.state),
        )
        self.assertIsInstance(act_prep.preparation_intents[0], FreneticSliverActivateIntent)
        _, act_res = execute_p2_b3_53_intent(engine, act_prep.preparation_intents[0])
        self.assertTrue(act_res["won"])
        self.assertEqual(act_res["outcome"], "exiled_pending_return")
        self.assertEqual(other_sliver.zone, "exile")
        self.assertTrue(
            any(
                isinstance(a, dict) and a.get("kind") == FRENETIC_SLIVER_DELAYED_RETURN_KEY
                for a in engine.state.annotations
            )
        )

        # Second resolution while already exiled does nothing and does NOT flip.
        _, second_res = execute_p2_b3_53_intent(engine, act_prep.preparation_intents[0])
        self.assertFalse(second_res["on_battlefield"])
        self.assertFalse(second_res["flipped"])
        self.assertEqual(second_res["outcome"], "not_on_battlefield")

        # Next end step returns it under owner C's control.
        returned = resolve_frenetic_sliver_end_step_returns(engine)
        self.assertEqual(len(returned), 1)
        self.assertEqual(other_sliver.zone, "battlefield")
        self.assertEqual(other_sliver.controller, "C")
        self.assertTrue(any(e.code == FRENETIC_SLIVER_RETURNED_EVENT for e in engine.state.events))

    def test_frenetic_sliver_lose_sacrifices_and_binder_p2_sb_113(self) -> None:
        lose_seed = _find_seed_for_frenetic_sliver("A", "frenetic-lose", "act-lose", False)
        engine = _build_engine(self.db, seed=lose_seed)
        frenetic = _add_card(
            engine,
            object_id="obj-frenetic-lose",
            ref="frenetic-lose",
            oracle_id=FRENETIC_SLIVER_ORACLE_ID,
            printed_name=FRENETIC_SLIVER_NAME,
            owner="A",
            type_line="Creature — Sliver",
        )
        intent = FreneticSliverActivateIntent(
            actor="A",
            source_ref=frenetic.ref,
            activation_key="act-lose",
            seed=lose_seed,
        )
        _, res = execute_p2_b3_53_intent(engine, intent)
        self.assertTrue(res["on_battlefield"])
        self.assertTrue(res["flipped"])
        self.assertFalse(res["won"])
        self.assertEqual(res["outcome"], "sacrificed")
        self.assertEqual(frenetic.zone, "graveyard")
        self.assertIn(frenetic.object_id, engine.state.players["A"].zones["graveyard"])
        self.assertTrue(any(e.code == FRENETIC_SLIVER_RESOLVED_EVENT for e in engine.state.events))

        item = StackItem(
            ref="stack-fg",
            stack_id="stack-1",
            label=FIERY_GAMBIT_NAME,
            kind="spell",
            controller="A",
        )
        bound = bind_p2_b3_53_effect(
            engine,
            item,
            {"op": FIERY_GAMBIT_OP, "p2_b3_53_version": 1},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "A")
        self.assertEqual(bound["_source_ref"], "stack-fg")
        self.assertEqual(bound["_seed"], lose_seed)
        self.assertIsNone(bind_p2_b3_53_effect(engine, item, {"op": "other_op"}))


if __name__ == "__main__":
    unittest.main()
