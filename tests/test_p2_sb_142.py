"""Unit tests for P2 Stage B batch ``p2-sb-142`` (``p2-b4-22``):
- Revival Experiment (``913ec957-5f4e-46b4-a819-9448837f72a3``)
- Ruxa, Patient Professor (``d760f2f0-6653-47c4-bd7b-aab2f398ddf2``)
"""

from __future__ import annotations

import json
import pathlib
import unittest

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine, GameConfig
from quorune.model import CardInstance, StackItem
from tests.common import resolve_pinned_card_db
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.combat_triggers_07_choices import (
    RevivalExperimentChoiceHandler,
    RuxaReturnChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES, execute_creation_intent
from quorune.semantic_runtime.combat_triggers_revival_ruxa_runtime import (
    P2_B4_22_INTENT_TYPES,
    P2_B4_22_OPS,
    REVIVAL_EXPERIMENT_EVENT,
    REVIVAL_EXPERIMENT_NAME,
    REVIVAL_EXPERIMENT_OP,
    REVIVAL_EXPERIMENT_ORACLE_ID,
    RUXA_NAME,
    RUXA_ORACLE_ID,
    RUXA_RETURN_EVENT,
    RUXA_RETURN_OP,
    RevivalExperimentIntent,
    RuxaReturnIntent,
    bind_p2_b4_22_effect,
    card_has_no_abilities,
    ruxa_can_assign_as_unblocked,
    ruxa_pt_bonus_for_creature,
    strip_reminder_text,
)


class _DummyContext:
    def __init__(self, query):
        self.query = query


def _make_engine(seed: int = 142):
    db = CardDatabase(resolve_pinned_card_db())
    deck_a = DeckDefinition(
        name="p2-sb-142-a",
        entries=[
            DeckEntry("Ruxa, Patient Professor", 1, "commander"),
            DeckEntry("Revival Experiment", 1, "mainboard"),
            DeckEntry("Forest", 10, "mainboard"),
            DeckEntry("Swamp", 10, "mainboard"),
        ],
        commanders=("Ruxa, Patient Professor",),
    )
    deck_b = DeckDefinition(
        name="p2-sb-142-b",
        entries=[
            DeckEntry("Ruxa, Patient Professor", 1, "commander"),
            DeckEntry("Forest", 10, "mainboard"),
        ],
        commanders=("Ruxa, Patient Professor",),
    )
    return CommanderEngine.create(
        db,
        {"P1": deck_a, "P2": deck_b},
        first_player="P1",
        config=GameConfig(seed=seed),
    )


def _add_card(
    engine,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "graveyard",
    type_line: str = "Creature — Bear",
    oracle_text: str = "",
    keywords: tuple[str, ...] = (),
    extra_annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann = {
        "type_line": type_line,
        "oracle_text": oracle_text,
        "keywords": list(keywords),
    }
    if extra_annotations:
        ann.update(extra_annotations)
    card = CardInstance(
        object_id=str(object_id),
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        marked_damage=0,
        annotations=ann,
    )
    engine.state.cards[card.object_id] = card
    if zone != "stack":
        zone_list = engine.state.players[owner if zone in ("graveyard", "hand", "library") else ctrl].zones[zone]
        if card.object_id not in zone_list:
            zone_list.append(card.object_id)
    return card


class TestP2Sb142(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_142(self):
        spec_path = pathlib.Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_22.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = {h["handler_id"]: h for h in spec["handlers"]}
        self.assertIn("p2-b4-22-revival-experiment", handlers)
        self.assertIn("p2-b4-22-ruxa-patient-professor", handlers)
        for h in handlers.values():
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        self.assertEqual(len(handlers["p2-b4-22-revival-experiment"]["nodes"]), 1)
        self.assertEqual(len(handlers["p2-b4-22-ruxa-patient-professor"]["nodes"]), 3)

        reg = default_semantic_choice_registry()
        self.assertIsNotNone(reg.handler_for_operation(REVIVAL_EXPERIMENT_OP))
        self.assertIsNotNone(reg.handler_for_operation(RUXA_RETURN_OP))
        for cls in P2_B4_22_INTENT_TYPES:
            self.assertIn(cls, CREATION_INTENT_TYPES)
        self.assertEqual(P2_B4_22_OPS, {REVIVAL_EXPERIMENT_OP, RUXA_RETURN_OP})

    def test_revival_experiment_returns_one_per_type_excludes_dup_and_exiles_self_p2_sb_142(self):
        engine = _make_engine(seed=14201)
        ctx = _DummyContext(engine)
        handler = RevivalExperimentChoiceHandler()

        spell_card = _add_card(
            engine,
            object_id="9001",
            ref="revival-exp-1",
            oracle_id=REVIVAL_EXPERIMENT_ORACLE_ID,
            printed_name=REVIVAL_EXPERIMENT_NAME,
            owner="P1",
            zone="stack",
            type_line="Sorcery",
        )
        # Artifact Creature (matches both artifact and creature)
        art_crea = _add_card(
            engine,
            object_id="9002",
            ref="gy-art-crea",
            oracle_id="00c0543c-2a1f-4425-8283-4062d74a1637",
            printed_name="Solemn Simulacrum",
            owner="P1",
            zone="graveyard",
            type_line="Artifact Creature — Golem",
        )
        crea = _add_card(
            engine,
            object_id="9003",
            ref="gy-crea",
            oracle_id="ec49dfcf-d16d-4621-af4b-4a6f09043221",
            printed_name="Runeclaw Bear",
            owner="P1",
            zone="graveyard",
            type_line="Creature — Bear",
        )
        land = _add_card(
            engine,
            object_id="9004",
            ref="gy-land",
            oracle_id="b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6",
            printed_name="Forest",
            owner="P1",
            zone="graveyard",
            type_line="Basic Land — Forest",
        )

        # Bind effect on stack item
        item = StackItem(
            ref="stack-revival-1",
            stack_id="stack-1",
            label=REVIVAL_EXPERIMENT_NAME,
            kind="spell",
            controller="P1",
            source_object_id=spell_card.object_id,
            context={"effects": []},
        )
        effect = bind_p2_b4_22_effect(
            engine,
            item,
            {"op": REVIVAL_EXPERIMENT_OP, "p2_b4_22_version": 1, "player": "P1"},
        )
        self.assertIsNotNone(effect)

        # Step 1: artifact type -> choose art_crea
        prep1 = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.public_context["current_type"], "artifact")
        self.assertEqual(prep1.request.choice.minimum, 0)
        self.assertEqual(prep1.request.choice.maximum, 1)
        self.assertIn(art_crea.ref, prep1.request.choice.legal_refs)
        comp1 = handler.complete(prep1.continuation_effect, {"card_refs": [art_crea.ref]}, engine)
        self.assertEqual(comp1.intents, ())
        self.assertEqual(len(comp1.prepend_effects), 1)

        # Step 2: creature type -> art_crea MUST be excluded; choose crea
        prep2 = handler.prepare(comp1.prepend_effects[0], ctx)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.public_context["current_type"], "creature")
        self.assertNotIn(art_crea.ref, prep2.request.choice.legal_refs)
        self.assertIn(crea.ref, prep2.request.choice.legal_refs)
        comp2 = handler.complete(prep2.continuation_effect, {"card_refs": [crea.ref]}, engine)
        self.assertEqual(comp2.intents, ())
        self.assertEqual(len(comp2.prepend_effects), 1)

        # Step 3: land type -> decline (choose []) to save 3 life
        prep3 = handler.prepare(comp2.prepend_effects[0], ctx)
        self.assertIsNotNone(prep3.request)
        self.assertEqual(prep3.request.public_context["current_type"], "land")
        self.assertIn(land.ref, prep3.request.choice.legal_refs)
        comp3 = handler.complete(prep3.continuation_effect, {"card_refs": []}, engine)
        self.assertEqual(len(comp3.intents), 1)
        intent = comp3.intents[0]
        self.assertIsInstance(intent, RevivalExperimentIntent)
        self.assertEqual(intent.chosen_refs, (art_crea.ref, crea.ref))

        start_life = engine.state.players["P1"].life
        actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "P1")
        self.assertEqual(details["returned_count"], 2)
        self.assertEqual(details["life_loss"], 6)
        self.assertTrue(details["exiled_self"])
        self.assertEqual(engine.state.players["P1"].life, start_life - 6)
        self.assertEqual(engine.state.cards[art_crea.object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[crea.object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[land.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[spell_card.object_id].zone, "exile")
        self.assertTrue(any(ev.code == REVIVAL_EXPERIMENT_EVENT for ev in engine.state.events))

    def test_revival_experiment_empty_graveyard_still_exiles_self_p2_sb_142(self):
        engine = _make_engine(seed=14202)
        ctx = _DummyContext(engine)
        handler = RevivalExperimentChoiceHandler()

        spell_card = _add_card(
            engine,
            object_id="9010",
            ref="revival-exp-empty",
            oracle_id=REVIVAL_EXPERIMENT_ORACLE_ID,
            printed_name=REVIVAL_EXPERIMENT_NAME,
            owner="P1",
            zone="stack",
            type_line="Sorcery",
        )
        prep = handler.prepare(
            {
                "op": REVIVAL_EXPERIMENT_OP,
                "p2_b4_22_version": 1,
                "player": "P1",
                "_actor": "P1",
                "_source_ref": spell_card.ref,
            },
            ctx,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        start_life = engine.state.players["P1"].life
        actor, details = execute_creation_intent(
            engine,
            RevivalExperimentIntent(actor="P1", source_ref=spell_card.ref, chosen_refs=()),
        )
        self.assertEqual(actor, "P1")
        self.assertEqual(details["returned_count"], 0)
        self.assertEqual(details["life_loss"], 0)
        self.assertTrue(details["exiled_self"])
        self.assertEqual(engine.state.players["P1"].life, start_life)
        self.assertEqual(engine.state.cards[spell_card.object_id].zone, "exile")

    def test_ruxa_no_abilities_helper_and_return_trigger_p2_sb_142(self):
        self.assertEqual(strip_reminder_text("(This is reminder text.)"), "")
        self.assertEqual(strip_reminder_text("Flying (It can't be blocked.)"), "Flying")

        engine = _make_engine(seed=14203)
        ctx = _DummyContext(engine)
        handler = RuxaReturnChoiceHandler()

        ruxa = _add_card(
            engine,
            object_id="9101",
            ref="ruxa-p1",
            oracle_id=RUXA_ORACLE_ID,
            printed_name=RUXA_NAME,
            owner="P1",
            zone="battlefield",
            type_line="Legendary Creature — Bear Druid",
            oracle_text="Whenever Ruxa enters or attacks, return target creature card with no abilities from your graveyard to your hand.",
        )
        vanilla = _add_card(
            engine,
            object_id="9102",
            ref="gy-vanilla",
            oracle_id="14c8f55d-d177-4c25-a931-ebeb9e6062a0",
            printed_name="Grizzly Bears",
            owner="P1",
            zone="graveyard",
            type_line="Creature — Bear",
            oracle_text="(Just a bear.)",
        )
        with_kw = _add_card(
            engine,
            object_id="9103",
            ref="gy-flying",
            oracle_id="000d5588-5a4c-434e-988d-396632ade42c",
            printed_name="Storm Crow",
            owner="P1",
            zone="graveyard",
            type_line="Creature — Bird",
            oracle_text="Flying",
            keywords=("Flying",),
        )
        opp_vanilla = _add_card(
            engine,
            object_id="9104",
            ref="gy-opp-vanilla",
            oracle_id="14c8f55d-d177-4c25-a931-ebeb9e6062a0",
            printed_name="Grizzly Bears",
            owner="P2",
            zone="graveyard",
            type_line="Creature — Bear",
            oracle_text="",
        )

        self.assertTrue(card_has_no_abilities(engine, vanilla))
        self.assertFalse(card_has_no_abilities(engine, with_kw))

        item = StackItem(
            ref="stack-ruxa-trig-1",
            stack_id="stack-2",
            label=RUXA_NAME,
            kind="trigger",
            controller="P1",
            source_object_id=ruxa.object_id,
            card_object_id=None,
            context={"effects": []},
        )
        effect = bind_p2_b4_22_effect(
            engine,
            item,
            {"op": RUXA_RETURN_OP, "p2_b4_22_version": 1, "player": "P1"},
        )
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, (vanilla.ref,))
        self.assertNotIn(with_kw.ref, prep.request.choice.legal_refs)
        self.assertNotIn(opp_vanilla.ref, prep.request.choice.legal_refs)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"card_ref": with_kw.ref}, engine)

        comp = handler.complete(prep.continuation_effect, {"card_ref": vanilla.ref}, engine)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], RuxaReturnIntent)

        actor, details = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(actor, "P1")
        self.assertEqual(details["returned_ref"], vanilla.ref)
        self.assertEqual(engine.state.cards[vanilla.object_id].zone, "hand")
        self.assertTrue(any(ev.code == RUXA_RETURN_EVENT for ev in engine.state.events))

    def test_ruxa_static_anthem_and_as_unblocked_rule_p2_sb_142(self):
        engine = _make_engine(seed=14204)
        _add_card(
            engine,
            object_id="9201",
            ref="ruxa-bf-p1",
            oracle_id=RUXA_ORACLE_ID,
            printed_name=RUXA_NAME,
            owner="P1",
            zone="battlefield",
            type_line="Legendary Creature — Bear Druid",
            oracle_text="Creatures you control with no abilities get +1/+1.",
        )
        vanilla = _add_card(
            engine,
            object_id="9202",
            ref="bf-vanilla-p1",
            oracle_id="0ee14128-3bec-4b65-8ee4-619337d4ed45",
            printed_name="Leatherback Baloth",
            owner="P1",
            zone="battlefield",
            type_line="Creature — Beast",
            oracle_text="",
        )
        granted = _add_card(
            engine,
            object_id="9203",
            ref="bf-granted-p1",
            oracle_id="14c8f55d-d177-4c25-a931-ebeb9e6062a0",
            printed_name="Grizzly Bears",
            owner="P1",
            zone="battlefield",
            type_line="Creature — Bear",
            oracle_text="",
            extra_annotations={"granted_abilities": ["flying"]},
        )
        opp_vanilla = _add_card(
            engine,
            object_id="9204",
            ref="bf-vanilla-p2",
            oracle_id="14c8f55d-d177-4c25-a931-ebeb9e6062a0",
            printed_name="Grizzly Bears",
            owner="P2",
            zone="battlefield",
            type_line="Creature — Bear",
            oracle_text="",
        )
        humiliated = _add_card(
            engine,
            object_id="9205",
            ref="bf-humiliated-p1",
            oracle_id="4b7ac066-e5c7-43e6-9e7e-2739b24a905d",
            printed_name="Serra Angel",
            owner="P1",
            zone="battlefield",
            type_line="Creature — Angel",
            oracle_text="Flying, vigilance",
            keywords=("Flying", "Vigilance"),
            extra_annotations={"lost_all_abilities": True},
        )

        self.assertEqual(ruxa_pt_bonus_for_creature(engine, vanilla), (1, 1))
        self.assertTrue(ruxa_can_assign_as_unblocked(engine, vanilla))

        self.assertEqual(ruxa_pt_bonus_for_creature(engine, granted), (0, 0))
        self.assertFalse(ruxa_can_assign_as_unblocked(engine, granted))

        self.assertEqual(ruxa_pt_bonus_for_creature(engine, opp_vanilla), (0, 0))
        self.assertFalse(ruxa_can_assign_as_unblocked(engine, opp_vanilla))

        self.assertEqual(ruxa_pt_bonus_for_creature(engine, humiliated), (1, 1))
        self.assertTrue(ruxa_can_assign_as_unblocked(engine, humiliated))

        # Second Ruxa stacks +1/+1
        _add_card(
            engine,
            object_id="9206",
            ref="ruxa-bf-p1-2",
            oracle_id=RUXA_ORACLE_ID,
            printed_name=RUXA_NAME,
            owner="P1",
            zone="battlefield",
            type_line="Legendary Creature — Bear Druid",
            oracle_text="Creatures you control with no abilities get +1/+1.",
        )
        self.assertEqual(ruxa_pt_bonus_for_creature(engine, vanilla), (2, 2))


if __name__ == "__main__":
    unittest.main()
