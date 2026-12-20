"""Stage B unit tests for P2 Batch 4 ``p2-sb-168`` (``p2-b4-48``).

Covers:
1. Lorthos, the Tidemaker (``d9fd4ff3-5ada-40f4-b949-6fe65624a0c4``)
2. Promise of Power (``fde459b2-f45f-40d2-b328-58f65440f494``)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig
from tests.common import resolve_pinned_card_db
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.tokens_counters_12_choices import (
    LorthosAttacksChoiceHandler,
    PromiseOfPowerChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.tokens_counters_lorthos_promise_runtime import (
    LORTHOS_CAPABILITY,
    LORTHOS_HANDLER_ID,
    LORTHOS_NAME,
    LORTHOS_OP,
    LORTHOS_ORACLE_ID,
    PROMISE_CAPABILITY,
    PROMISE_HANDLER_ID,
    PROMISE_MODE_BOTH,
    PROMISE_MODE_DRAW,
    PROMISE_MODE_TOKEN,
    PROMISE_NAME,
    PROMISE_OP,
    PROMISE_ORACLE_ID,
    LorthosAttacksIntent,
    PromiseOfPowerIntent,
    available_mana_total,
    bind_p2_b4_48_effect,
)
from quorune.tap_state import NEXT_UNTAP_PROHIBITION_ANNOTATION


_REPO_ROOT = Path(__file__).resolve().parent.parent
_SPEC_PATH = _REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_48.json"


def _make_engine(seed: int = 16801) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    deck = DeckDefinition(
        name="p2_sb_168_test",
        entries=[
            DeckEntry("Lorthos, the Tidemaker", 1, "commander"),
            DeckEntry("Island", 99, "mainboard"),
        ],
        commanders=["Lorthos, the Tidemaker"],
    )
    deck_opp = DeckDefinition(
        name="p2_sb_168_opp",
        entries=[
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 99, "mainboard"),
        ],
        commanders=["Isamaru, Hound of Konda"],
    )
    return CommanderEngine.create(
        db,
        {"p1": deck, "p2": deck_opp},
        first_player="p1",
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
    tapped: bool = False,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        zone=zone,
        owner=owner,
        controller=ctrl,
        tapped=tapped,
        marked_damage=0,
        annotations={},
    )
    engine.state.cards[object_id] = card
    engine.state.players[ctrl].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2Sb168(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_168(self) -> None:
        self.assertTrue(_SPEC_PATH.is_file())
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(by_name.keys()), {LORTHOS_NAME, PROMISE_NAME})

        # Ensure no oracle_id / oracle_text_hash keys leaked into handler dicts.
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        # Ensure reminder text was stripped from Promise of Power Entwine line.
        promise_materials = [
            node["match"].get("exact_material", "")
            for node in by_name[PROMISE_NAME]["nodes"]
        ]
        self.assertIn("Entwine {4}", promise_materials)
        self.assertFalse(any("Choose both if you pay" in m for m in promise_materials))

        registry = default_semantic_choice_registry()
        self.assertIsNotNone(registry.handler_for_operation(LORTHOS_OP))
        self.assertIsNotNone(registry.handler_for_operation(PROMISE_OP))
        self.assertIn(LorthosAttacksIntent, CREATION_INTENT_TYPES)
        self.assertIn(PromiseOfPowerIntent, CREATION_INTENT_TYPES)

        db = CardDatabase(resolve_pinned_card_db())
        lorthos_rec = db.lookup(LORTHOS_NAME)
        promise_rec = db.lookup(PROMISE_NAME)
        self.assertEqual(lorthos_rec.oracle_id, LORTHOS_ORACLE_ID)
        self.assertEqual(promise_rec.oracle_id, PROMISE_ORACLE_ID)

    def test_lorthos_declines_or_insufficient_mana_p2_sb_168(self) -> None:
        engine = _make_engine(16802)
        handler = LorthosAttacksChoiceHandler()
        effect = {
            "op": LORTHOS_OP,
            "p2_b4_48_version": 1,
            "_actor": "p1",
            "_source_ref": "lorthos_1",
        }
        ctx = SimpleNamespace(host=engine)

        # With empty mana pool, prepare auto-continues with insufficient_mana.
        engine.state.players["p1"].mana_pool = {}
        prep = handler.prepare(effect, ctx)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.auto_continue.reason, "insufficient_mana")

        # With 8 mana, prepare prompts pay_mana; declining emits pay_mana=False.
        engine.state.players["p1"].mana_pool = {"U": 4, "C": 4}
        prep2 = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.field_name, "pay_mana")
        comp = handler.complete(effect, {"pay_mana": "no"}, ctx)
        self.assertEqual(len(comp.intents), 1)
        execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(available_mana_total(engine, "p1"), 8)

    def test_lorthos_pays_8_taps_and_freezes_up_to_8_p2_sb_168(self) -> None:
        engine = _make_engine(16803)
        handler = LorthosAttacksChoiceHandler()
        island_oid = engine.state.players["p1"].zones["library"][0]
        island_rec = engine.card_db.lookup("Island")
        swamp_rec = engine.card_db.lookup("Swamp")

        untapped = _add_card(
            engine,
            object_id="obj_opp_untapped",
            ref="opp_untapped",
            oracle_id=swamp_rec.oracle_id,
            printed_name="Swamp",
            owner="p2",
            tapped=False,
        )
        already_tapped = _add_card(
            engine,
            object_id="obj_opp_tapped",
            ref="opp_tapped",
            oracle_id=swamp_rec.oracle_id,
            printed_name="Swamp",
            owner="p2",
            tapped=True,
        )
        own_perm = _add_card(
            engine,
            object_id="obj_own_perm",
            ref="own_perm",
            oracle_id=island_rec.oracle_id,
            printed_name="Island",
            owner="p1",
            tapped=False,
        )
        self.assertTrue(island_oid)

        engine.state.players["p1"].mana_pool = {"U": 5, "C": 4}
        effect = {
            "op": LORTHOS_OP,
            "p2_b4_48_version": 1,
            "_actor": "p1",
            "_source_ref": "lorthos_src",
            "pay_mana": True,
        }
        ctx = SimpleNamespace(host=engine)
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        chosen = [untapped.ref, already_tapped.ref, own_perm.ref]
        comp = handler.complete(effect, {"target_refs": chosen}, ctx)
        self.assertEqual(len(comp.intents), 1)
        actor, payload = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(payload["paid"])
        # 9 - 8 = 1 mana remaining.
        self.assertEqual(available_mana_total(engine, "p1"), 1)
        self.assertTrue(untapped.tapped)
        self.assertTrue(already_tapped.tapped)
        self.assertTrue(own_perm.tapped)
        # All three carry does_not_untap_next (including already-tapped per ruling).
        self.assertTrue(untapped.annotations.get(NEXT_UNTAP_PROHIBITION_ANNOTATION))
        self.assertTrue(already_tapped.annotations.get(NEXT_UNTAP_PROHIBITION_ANNOTATION))
        self.assertTrue(own_perm.annotations.get(NEXT_UNTAP_PROHIBITION_ANNOTATION))
        # Control change before next untap preserves the freeze annotation on the permanent.
        engine.move_card(untapped.object_id, "battlefield", controller="p1")
        self.assertTrue(untapped.annotations.get(NEXT_UNTAP_PROHIBITION_ANNOTATION))

    def test_promise_of_power_draw_and_token_modes_p2_sb_168(self) -> None:
        engine = _make_engine(16804)
        handler = PromiseOfPowerChoiceHandler()
        ctx = SimpleNamespace(host=engine)

        # Draw 5 cards and lose 5 life mode.
        before_hand = len(engine.state.players["p1"].zones["hand"])
        before_life = engine.state.players["p1"].life
        effect = {
            "op": PROMISE_OP,
            "p2_b4_48_version": 1,
            "_actor": "p1",
            "_source_ref": "promise_1",
        }
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.field_name, "mode")
        comp = handler.complete(effect, {"mode": PROMISE_MODE_DRAW}, ctx)
        _, payload = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(payload["cards_drawn"], 5)
        self.assertEqual(len(engine.state.players["p1"].zones["hand"]), before_hand + 5)
        self.assertEqual(engine.state.players["p1"].life, before_life - 5)
        self.assertEqual(payload["token_ref"], "")

        # Token-only mode creates X/X black Demon token with flying where X = current hand size.
        hand_now = len(engine.state.players["p1"].zones["hand"])
        comp_tok = handler.complete(effect, {"mode": PROMISE_MODE_TOKEN}, ctx)
        _, payload_tok = execute_creation_intent(engine, comp_tok.intents[0])
        self.assertEqual(payload_tok["token_x"], hand_now)
        self.assertTrue(payload_tok["token_ref"])
        token = next(
            c for c in engine.state.cards.values() if c.ref == payload_tok["token_ref"]
        )
        self.assertEqual(token.zone, "battlefield")
        self.assertEqual(token.controller, "p1")

    def test_promise_of_power_entwine_draws_before_token_p2_sb_168(self) -> None:
        engine = _make_engine(16805)
        handler = PromiseOfPowerChoiceHandler()
        ctx = SimpleNamespace(host=engine)
        before_hand = len(engine.state.players["p1"].zones["hand"])
        before_life = engine.state.players["p1"].life

        effect = {
            "op": PROMISE_OP,
            "p2_b4_48_version": 1,
            "_actor": "p1",
            "_source_ref": "promise_entwine",
        }
        comp = handler.complete(effect, {"mode": PROMISE_MODE_BOTH, "entwined": True}, ctx)
        _, payload = execute_creation_intent(engine, comp.intents[0])
        self.assertTrue(payload["entwined"])
        self.assertEqual(payload["cards_drawn"], 5)
        self.assertEqual(payload["life_lost"], 5)
        self.assertEqual(engine.state.players["p1"].life, before_life - 5)
        # Ruling 2004-12-01: the five drawn cards count toward the Demon's P/T.
        self.assertEqual(payload["token_x"], before_hand + 5)

        # Binder check for both ops.
        item = SimpleNamespace(
            controller="p1",
            source_object_id=None,
            ref="stack_item_1",
        )
        bound = bind_p2_b4_48_effect(
            engine,
            item,
            {"op": PROMISE_OP, "p2_b4_48_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "stack_item_1")
        self.assertEqual(
            LORTHOS_CAPABILITY,
            "trigger.lorthos_the_tidemaker.attacks_pay_8_tap_freeze_up_to_8",
        )
        self.assertEqual(
            PROMISE_CAPABILITY,
            "spell.promise_of_power.modal_entwine_draw_life_or_demon_token",
        )


if __name__ == "__main__":
    unittest.main()
