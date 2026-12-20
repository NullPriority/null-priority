"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-144`` (``p2-b4-24``).

Covers 2 cards:
1. Zaffai, Thunder Conductor (``02d529df-6299-4e8f-9794-70c8061efdc4``, C21)
   - ``Magecraft — Whenever you cast or copy an instant or sorcery spell,
     scry 1. If that spell's mana value is 5 or greater, create a 4/4 blue
     and red Elemental creature token. If that spell's mana value is 10 or
     greater, Zaffai deals 10 damage to an opponent chosen at random.``
2. Niko Defies Destiny (``e79bf038-071e-448e-ad95-234c207a9575``, KHM)
   - ``I — You gain 2 life for each foretold card you own in exile.``
   - ``II — Add {W}{U}. Spend this mana only to foretell cards or cast
     spells that have foretell.``
   - ``III — Return target card with foretell from your graveyard to your
     hand.``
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
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES
from quorune.semantic_runtime.p2_mana_casting_08_runtime import (
    NIKO_CHAPTER_1_CAPABILITY,
    NIKO_CHAPTER_1_EVENT,
    NIKO_CHAPTER_1_OP,
    NIKO_CHAPTER_2_CAPABILITY,
    NIKO_CHAPTER_2_EVENT,
    NIKO_CHAPTER_2_OP,
    NIKO_CHAPTER_3_CAPABILITY,
    NIKO_CHAPTER_3_EVENT,
    NIKO_CHAPTER_3_OP,
    NIKO_DEFIES_DESTINY_NAME,
    NIKO_DEFIES_DESTINY_ORACLE_ID,
    NIKO_RESTRICTED_MANA_STATS_KEY,
    P2_B4_24_INTENT_TYPES,
    P2_B4_24_OPS,
    ZAFFAI_CAPABILITY,
    ZAFFAI_EVENT,
    ZAFFAI_NAME,
    ZAFFAI_OP,
    ZAFFAI_ORACLE_ID,
    ZAFFAI_TOKEN_NAME,
    NikoChapter1Intent,
    NikoChapter2Intent,
    NikoChapter3Intent,
    ZaffaiMagecraftIntent,
    bind_p2_b4_24_effect,
    execute_p2_b4_24_intent,
    niko_can_spend_restricted_mana_for,
    niko_restricted_mana_entries,
    select_zaffai_random_opponent,
)


def _make_engine(seed: int = 24) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    deck_a = DeckDefinition(
        name="Deck A",
        entries=(
            DeckEntry("Island", 40, "mainboard"),
            DeckEntry("Plains", 30, "mainboard"),
            DeckEntry("Mountain", 28, "mainboard"),
            DeckEntry(NIKO_DEFIES_DESTINY_NAME, 1, "mainboard"),
            DeckEntry(ZAFFAI_NAME, 1, "commander"),
        ),
        commanders=(ZAFFAI_NAME,),
    )
    deck_b = DeckDefinition(
        name="Deck B",
        entries=(
            DeckEntry("Forest", 99, "mainboard"),
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
        ),
        commanders=("Isamaru, Hound of Konda",),
    )
    deck_c = DeckDefinition(
        name="Deck C",
        entries=(
            DeckEntry("Swamp", 99, "mainboard"),
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
        ),
        commanders=("Isamaru, Hound of Konda",),
    )
    return CommanderEngine.create(
        db,
        {"p1": deck_a, "p2": deck_b, "p3": deck_c},
        first_player="p1",
        config=GameConfig(seed=seed),
    )


def _add_card(
    engine: CommanderEngine,
    *,
    object_id: str,
    ref: str,
    owner: str,
    zone: str,
    printed_name: str,
    oracle_id: str,
    annotations: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=owner,
        controller=owner,
        zone=zone,
        annotations=dict(annotations or {}),
    )
    engine.state.cards[object_id] = card
    engine.state.players[owner].zones.setdefault(zone, []).append(object_id)
    return card


def _ctx(engine: CommanderEngine, actor: str = "p1") -> SimpleNamespace:
    return SimpleNamespace(state=engine.state, actor=actor, db=engine.card_db)


class TestP2Sb144(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_144(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_24.json"
        )
        doc = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(doc["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in doc["handlers"]}
        self.assertEqual(
            handler_ids,
            {
                "p2-b4-24-zaffai-thunder-conductor",
                "p2-b4-24-niko-defies-destiny",
            },
        )
        for handler in doc["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        for op in (ZAFFAI_OP, NIKO_CHAPTER_1_OP, NIKO_CHAPTER_2_OP, NIKO_CHAPTER_3_OP):
            self.assertIn(op, P2_B4_24_OPS)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B4_24_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        loaded = load_p2_wire_spec_handlers()
        loaded_names = {name for h in loaded for name in h.face_names}
        self.assertIn(ZAFFAI_NAME, loaded_names)
        self.assertIn(NIKO_DEFIES_DESTINY_NAME, loaded_names)

        frag_path = (
            Path(__file__).resolve().parent.parent
            / "local"
            / "cap-fragments"
            / "p2_sb_144.json"
        )
        if frag_path.exists():
            frag = json.loads(frag_path.read_text(encoding="utf-8"))
            self.assertEqual(frag["batch_id"], "p2-sb-144")
            self.assertEqual(frag["bundle_id"], "p2-b4-24")
            for card in frag["cards"]:
                self.assertNotIn("test_modules", card)
                self.assertIn(
                    card["oracle_id"],
                    {ZAFFAI_ORACLE_ID, NIKO_DEFIES_DESTINY_ORACLE_ID},
                )

    def test_zaffai_scry_only_low_mv_p2_sb_144(self) -> None:
        engine = _make_engine(seed=101)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(ZAFFAI_OP)
        lib = engine.state.players["p1"].zones["library"]
        top_card = engine.state.cards[lib[-1]]
        second_card = engine.state.cards[lib[-2]]
        bf_before = len(engine.state.players["p1"].zones["battlefield"])
        p2_life_before = engine.state.players["p2"].life
        p3_life_before = engine.state.players["p3"].life

        item = StackItem(
            ref="stk-zaffai-1",
            stack_id="stk-zaffai-1",
            label="Zaffai Magecraft",
            kind="trigger",
            controller="p1",
            source_object_id="obj-zaffai",
            card_object_id=None,
            context={
                "effects": [
                    {
                        "op": ZAFFAI_OP,
                        "p2_b4_24_version": 1,
                        "player": "$controller",
                    }
                ],
                "spell_mana_value": 2,
                "spell_ref": "spell-opt",
                "spell_is_copy": False,
            },
        )
        bound = bind_p2_b4_24_effect(engine, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        assert bound is not None
        self.assertEqual(bound["_spell_mana_value"], 2)

        prep = handler.prepare(bound, _ctx(engine, "p1"))
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, (top_card.ref,))

        completion = handler.complete(
            prep.continuation_effect,
            _ctx(engine, "p1"),
            {"bottom_refs": [top_card.ref]},
        )
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, ZaffaiMagecraftIntent)

        _actor, details = execute_p2_b4_24_intent(engine, intent)
        self.assertEqual(details["moved_to_bottom"], [top_card.ref])
        self.assertEqual(details["created_token_refs"], [])
        self.assertEqual(details["damage_dealt"], 0)
        self.assertEqual(engine.state.players["p1"].zones["library"][0], top_card.object_id)
        self.assertEqual(engine.state.players["p1"].zones["library"][-1], second_card.object_id)
        self.assertEqual(len(engine.state.players["p1"].zones["battlefield"]), bf_before)
        self.assertEqual(engine.state.players["p2"].life, p2_life_before)
        self.assertEqual(engine.state.players["p3"].life, p3_life_before)
        self.assertTrue(any(e.code == ZAFFAI_EVENT for e in engine.state.events))

    def test_zaffai_mv_5_creates_elemental_token_p2_sb_144(self) -> None:
        engine = _make_engine(seed=202)
        p2_life_before = engine.state.players["p2"].life
        p3_life_before = engine.state.players["p3"].life
        intent = ZaffaiMagecraftIntent(
            actor="p1",
            source_ref="src-zaffai",
            spell_mana_value=5,
            top_refs=(),
            bottom_refs=(),
            spell_ref="spell-mv5",
            spell_is_copy=True,
        )
        _actor, details = execute_p2_b4_24_intent(engine, intent)
        self.assertEqual(len(details["created_token_refs"]), 1)
        self.assertEqual(details["damage_dealt"], 0)
        token_ref = details["created_token_refs"][0]
        token = next(c for c in engine.state.cards.values() if c.ref == token_ref)
        self.assertEqual(token.printed_name, ZAFFAI_TOKEN_NAME)
        self.assertEqual(token.zone, "battlefield")
        self.assertEqual(token.controller, "p1")
        self.assertEqual(engine.state.players["p2"].life, p2_life_before)
        self.assertEqual(engine.state.players["p3"].life, p3_life_before)

    def test_zaffai_mv_10_token_and_random_damage_p2_sb_144(self) -> None:
        engine = _make_engine(seed=303)
        expected_target = select_zaffai_random_opponent(
            engine,
            actor="p1",
            source_ref="src-zaffai",
            spell_ref="spell-mv10",
            ordinal=1,
        )
        self.assertIn(expected_target, {"p2", "p3"})
        assert expected_target is not None
        other_opponent = "p3" if expected_target == "p2" else "p2"
        target_life_before = engine.state.players[expected_target].life
        other_life_before = engine.state.players[other_opponent].life

        intent = ZaffaiMagecraftIntent(
            actor="p1",
            source_ref="src-zaffai",
            spell_mana_value=10,
            top_refs=(),
            bottom_refs=(),
            spell_ref="spell-mv10",
            spell_is_copy=False,
            ordinal=1,
        )
        _actor, details = execute_p2_b4_24_intent(engine, intent)
        self.assertEqual(len(details["created_token_refs"]), 1)
        self.assertEqual(details["damaged_opponent"], expected_target)
        self.assertEqual(details["damage_dealt"], 10)
        self.assertEqual(engine.state.players[expected_target].life, target_life_before - 10)
        self.assertEqual(engine.state.players[other_opponent].life, other_life_before)

    def test_zaffai_empty_library_auto_continue_p2_sb_144(self) -> None:
        engine = _make_engine(seed=404)
        engine.state.players["p1"].zones["library"] = []
        handler = default_semantic_choice_registry().handler_for_operation(ZAFFAI_OP)
        prep = handler.prepare(
            {
                "op": ZAFFAI_OP,
                "p2_b4_24_version": 1,
                "_actor": "p1",
                "_source_ref": "src-zaffai",
                "_spell_mana_value": 5,
            },
            _ctx(engine, "p1"),
        )
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        _actor, details = execute_p2_b4_24_intent(engine, prep.preparation_intents[0])
        self.assertEqual(len(details["created_token_refs"]), 1)

    def test_niko_chapter_1_life_gain_per_foretold_p2_sb_144(self) -> None:
        engine = _make_engine(seed=505)
        _add_card(
            engine,
            object_id="ft-1",
            ref="ref-ft-1",
            owner="p1",
            zone="exile",
            printed_name="Behold the Multiverse",
            oracle_id=NIKO_DEFIES_DESTINY_ORACLE_ID,
            annotations={"foretold": True},
        )
        _add_card(
            engine,
            object_id="ft-2",
            ref="ref-ft-2",
            owner="p1",
            zone="exile",
            printed_name="Saw It Coming",
            oracle_id=NIKO_DEFIES_DESTINY_ORACLE_ID,
            annotations={"exile_reason": "foretell"},
        )
        # Non-foretold card owned by p1 in exile should NOT count.
        _add_card(
            engine,
            object_id="ex-non-ft",
            ref="ref-ex-non-ft",
            owner="p1",
            zone="exile",
            printed_name="Island",
            oracle_id=NIKO_DEFIES_DESTINY_ORACLE_ID,
            annotations={},
        )
        # Foretold card owned by p2 in exile should NOT count for p1.
        _add_card(
            engine,
            object_id="ft-opp",
            ref="ref-ft-opp",
            owner="p2",
            zone="exile",
            printed_name="Saw It Coming",
            oracle_id=NIKO_DEFIES_DESTINY_ORACLE_ID,
            annotations={"foretold": True},
        )

        life_before = engine.state.players["p1"].life
        handler = default_semantic_choice_registry().handler_for_operation(NIKO_CHAPTER_1_OP)
        prep = handler.prepare(
            {
                "op": NIKO_CHAPTER_1_OP,
                "p2_b4_24_version": 1,
                "_actor": "p1",
                "_source_ref": "src-niko",
            },
            _ctx(engine, "p1"),
        )
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        intent = prep.preparation_intents[0]
        self.assertIsInstance(intent, NikoChapter1Intent)
        _actor, details = execute_p2_b4_24_intent(engine, intent)
        self.assertEqual(details["foretold_count"], 2)
        self.assertEqual(details["life_gained"], 4)
        self.assertEqual(engine.state.players["p1"].life, life_before + 4)
        self.assertTrue(any(e.code == NIKO_CHAPTER_1_EVENT for e in engine.state.events))

    def test_niko_chapter_2_adds_restricted_wu_p2_sb_144(self) -> None:
        engine = _make_engine(seed=606)
        pool_before = dict(engine.state.players["p1"].mana_pool)
        handler = default_semantic_choice_registry().handler_for_operation(NIKO_CHAPTER_2_OP)
        prep = handler.prepare(
            {
                "op": NIKO_CHAPTER_2_OP,
                "p2_b4_24_version": 1,
                "_actor": "p1",
                "_source_ref": "src-niko",
            },
            _ctx(engine, "p1"),
        )
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        intent = prep.preparation_intents[0]
        self.assertIsInstance(intent, NikoChapter2Intent)
        _actor, details = execute_p2_b4_24_intent(engine, intent)
        self.assertEqual(details["mana_added"], {"W": 1, "U": 1})
        self.assertEqual(
            engine.state.players["p1"].mana_pool.get("W", 0),
            pool_before.get("W", 0) + 1,
        )
        self.assertEqual(
            engine.state.players["p1"].mana_pool.get("U", 0),
            pool_before.get("U", 0) + 1,
        )
        entries = niko_restricted_mana_entries(engine, "p1")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["kind"], NIKO_RESTRICTED_MANA_STATS_KEY)
        self.assertTrue(niko_can_spend_restricted_mana_for("foretell"))
        self.assertTrue(niko_can_spend_restricted_mana_for("cast_foretell_spell"))
        self.assertFalse(niko_can_spend_restricted_mana_for("cast_normal_spell"))
        self.assertTrue(any(e.code == NIKO_CHAPTER_2_EVENT for e in engine.state.events))

    def test_niko_chapter_3_return_foretell_from_graveyard_p2_sb_144(self) -> None:
        engine = _make_engine(seed=707)
        ft_card = _add_card(
            engine,
            object_id="gy-ft-1",
            ref="ref-gy-ft-1",
            owner="p1",
            zone="graveyard",
            printed_name="Saw It Coming",
            oracle_id=NIKO_DEFIES_DESTINY_ORACLE_ID,
            annotations={"keywords": ["Foretell"]},
        )
        non_ft_card = _add_card(
            engine,
            object_id="gy-non-ft-1",
            ref="ref-gy-non-ft-1",
            owner="p1",
            zone="graveyard",
            printed_name="Island",
            oracle_id=NIKO_DEFIES_DESTINY_ORACLE_ID,
            annotations={"keywords": []},
        )
        handler = default_semantic_choice_registry().handler_for_operation(NIKO_CHAPTER_3_OP)
        prep = handler.prepare(
            {
                "op": NIKO_CHAPTER_3_OP,
                "p2_b4_24_version": 1,
                "_actor": "p1",
                "_source_ref": "src-niko",
            },
            _ctx(engine, "p1"),
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, (ft_card.ref,))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep.continuation_effect,
                _ctx(engine, "p1"),
                {"target_ref": non_ft_card.ref},
            )

        completion = handler.complete(
            prep.continuation_effect,
            _ctx(engine, "p1"),
            {"target_ref": ft_card.ref},
        )
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, NikoChapter3Intent)
        _actor, details = execute_p2_b4_24_intent(engine, intent)
        self.assertEqual(details["outcome"], "returned_to_hand")
        self.assertIn(ft_card.object_id, engine.state.players["p1"].zones["hand"])
        self.assertNotIn(ft_card.object_id, engine.state.players["p1"].zones["graveyard"])
        self.assertTrue(any(e.code == NIKO_CHAPTER_3_EVENT for e in engine.state.events))

    def test_niko_chapter_3_auto_continue_when_no_targets_p2_sb_144(self) -> None:
        engine = _make_engine(seed=808)
        handler = default_semantic_choice_registry().handler_for_operation(NIKO_CHAPTER_3_OP)
        prep = handler.prepare(
            {
                "op": NIKO_CHAPTER_3_OP,
                "p2_b4_24_version": 1,
                "_actor": "p1",
                "_source_ref": "src-niko",
            },
            _ctx(engine, "p1"),
        )
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(prep.auto_continue.reason, "no_legal_foretell_targets")


if __name__ == "__main__":
    unittest.main()
