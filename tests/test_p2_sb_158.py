"""Stage B unit tests for P2 Batch 4 ``p2-sb-158`` (``p2-b4-38``):
Fortunate Few & Kindred Charge.
"""

from __future__ import annotations

import json
import pathlib
import unittest
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.p2_combat_triggers_05_choices import (
    FortunateFewChoiceHandler,
    KindredChargeChoiceHandler,
    KindredChargeDelayedExileChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_combat_triggers_17_runtime import (
    FORTUNATE_FEW_EVENT,
    FORTUNATE_FEW_OP,
    FORTUNATE_FEW_ORACLE_ID,
    KINDRED_CHARGE_EVENT,
    KINDRED_CHARGE_EXILE_EVENT,
    KINDRED_CHARGE_EXILE_OP,
    KINDRED_CHARGE_OP,
    KINDRED_CHARGE_ORACLE_ID,
    KINDRED_CHARGE_RIDERS_STAT,
    FortunateFewIntent,
    KindredChargeDelayedExileIntent,
    KindredChargeIntent,
    bind_p2_b4_38_effect,
    fortunate_few_legal_refs,
    fortunate_few_player_order,
    queue_kindred_charge_end_step_triggers,
)

# Real pinned DB oracle_ids
OID_PLAINS = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"
OID_MOUNTAIN = "a3fb7228-e76b-4e96-a40e-20b5fed75685"
OID_SOL_RING = "6ad8011d-3471-4369-9d68-b264cc027487"
OID_GRIZZLY_BEARS = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
OID_LLANOWAR_ELVES = "68954295-54e3-4303-a6bc-fc4547a4e3a3"
OID_GOBLIN_PIKER = "50608184-90d3-43d2-a221-deb186c78323"
OID_DARKSTEEL_RELIC = "2bda1fb1-528c-4e66-89f1-bb1a85e9181e"
OID_AMOEBOID_CHANGELING = "68865793-daeb-4c55-80cb-12853f9f96c4"
OID_KRENKO = "68418069-f615-40ef-ae0d-764192acae00"


def _make_deck(name: str, commander: str, land: str) -> DeckDefinition:
    return DeckDefinition(
        name=name,
        entries=(
            DeckEntry(commander, 1, "commander"),
            DeckEntry(land, 99, "mainboard"),
        ),
        commanders=(commander,),
    )


PINNED_DB_PATH = (
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)


def _create_engine(seats: tuple[str, ...] = ("p1", "p2", "p3")) -> CommanderEngine:
    db = CardDatabase(PINNED_DB_PATH)
    decks = {
        seat: _make_deck(f"Deck {seat}", "Krenko, Mob Boss", "Mountain")
        for seat in seats
    }
    return CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=158),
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
    annotations: dict | None = None,
    temporary_keywords: list[str] | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )
    if temporary_keywords:
        card.temporary_keywords = list(temporary_keywords)
    engine.state.cards[object_id] = card
    if zone == "battlefield":
        bf = engine.state.players[card.controller].zones.get("battlefield")
        if bf is not None and object_id not in bf:
            bf.append(object_id)
    return card


def _ctx(engine: CommanderEngine, actor: str, *, continuation_effect=None):
    return SimpleNamespace(
        actor=actor,
        source_ref="stack:1",
        query=SimpleNamespace(host=engine),
        host=engine,
        continuation_effect=continuation_effect,
    )


class TestP2Sb158(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_158(self) -> None:
        spec_path = (
            pathlib.Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_38.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        handlers = data["handlers"]
        self.assertEqual(len(handlers), 2)
        for h in handlers:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)
            self.assertTrue(h["nodes"][0]["lowerable"])

        registry = default_semantic_choice_registry()
        for op in (FORTUNATE_FEW_OP, KINDRED_CHARGE_OP, KINDRED_CHARGE_EXILE_OP):
            self.assertIsNotNone(registry.handler_for_operation(op))

        self.assertIn(FortunateFewIntent, CREATION_INTENT_TYPES)
        self.assertIn(KindredChargeIntent, CREATION_INTENT_TYPES)
        self.assertIn(KindredChargeDelayedExileIntent, CREATION_INTENT_TYPES)

        engine = _create_engine(("p1", "p2"))
        item = StackItem(
            stack_id="1",
            ref="stack:1",
            kind="spell",
            controller="p1",
            card_object_id=None,
            source_object_id=None,
            label="Fortunate Few",
            context={"effects": []},
        )
        for op in (FORTUNATE_FEW_OP, KINDRED_CHARGE_OP, KINDRED_CHARGE_EXILE_OP):
            bound = bind_p2_b4_38_effect(
                engine,
                item,
                {"op": op, "p2_b4_38_version": 1, "player": "$controller"},
            )
            self.assertIsNotNone(bound)
            self.assertEqual(bound["_actor"], "p1")

        self.assertEqual(FORTUNATE_FEW_ORACLE_ID, "d732d9b8-dea0-41c4-8cff-67b2b3d36ecb")
        self.assertEqual(KINDRED_CHARGE_ORACLE_ID, "eb0b5b5f-54d3-49c6-9ad8-d44a5551acdb")

    def test_fortunate_few_apnap_choice_and_destroy_p2_sb_158(self) -> None:
        engine = _create_engine(("p1", "p2", "p3"))
        # Clear any default permanents so assertions are exact
        for c in list(engine.state.cards.values()):
            if c.zone == "battlefield":
                c.zone = "library"

        land_p1 = _add_card(
            engine,
            object_id="ff_land_p1",
            ref="ff:land:p1",
            oracle_id=OID_PLAINS,
            printed_name="Plains",
            owner="p1",
            annotations={"type_line": "Basic Land — Plains"},
        )
        p1_ring = _add_card(
            engine,
            object_id="ff_ring_p1",
            ref="ff:ring:p1",
            oracle_id=OID_SOL_RING,
            printed_name="Sol Ring",
            owner="p1",
            annotations={"type_line": "Artifact"},
        )
        p1_bear = _add_card(
            engine,
            object_id="ff_bear_p1",
            ref="ff:bear:p1",
            oracle_id=OID_GRIZZLY_BEARS,
            printed_name="Grizzly Bears",
            owner="p1",
            annotations={"type_line": "Creature — Bear"},
        )
        p2_elf = _add_card(
            engine,
            object_id="ff_elf_p2",
            ref="ff:elf:p2",
            oracle_id=OID_LLANOWAR_ELVES,
            printed_name="Llanowar Elves",
            owner="p2",
            annotations={"type_line": "Creature — Elf Druid"},
        )
        p2_goblin = _add_card(
            engine,
            object_id="ff_gob_p2",
            ref="ff:gob:p2",
            oracle_id=OID_GOBLIN_PIKER,
            printed_name="Goblin Piker",
            owner="p2",
            annotations={"type_line": "Creature — Goblin Warrior"},
        )
        p3_bear = _add_card(
            engine,
            object_id="ff_bear_p3",
            ref="ff:bear:p3",
            oracle_id=OID_GRIZZLY_BEARS,
            printed_name="Grizzly Bears",
            owner="p3",
            annotations={"type_line": "Creature — Bear"},
        )
        p3_relic = _add_card(
            engine,
            object_id="ff_relic_p3",
            ref="ff:relic:p3",
            oracle_id=OID_DARKSTEEL_RELIC,
            printed_name="Darksteel Relic",
            owner="p3",
            annotations={"type_line": "Artifact", "indestructible": True},
        )

        self.assertEqual(fortunate_few_player_order(engine.state, "p1"), ("p1", "p2", "p3"))

        handler = FortunateFewChoiceHandler()
        effect = {
            "op": FORTUNATE_FEW_OP,
            "p2_b4_38_version": 1,
            "_actor": "p1",
            "player": "p1",
            "_source_ref": "ff:spell",
            "_source_object_id": None,
        }

        # Step 1: p1 chooses a nonland permanent they don't control
        prep1 = handler.prepare(effect, _ctx(engine, "p1"))
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.public_context["chooser"], "p1")
        self.assertNotIn(p1_ring.ref, prep1.request.choice.legal_refs)
        self.assertNotIn(land_p1.ref, prep1.request.choice.legal_refs)
        self.assertIn(p2_elf.ref, prep1.request.choice.legal_refs)

        comp1 = handler.complete(
            prep1.continuation_effect,
            {"chosen_ref": p2_elf.ref},
            _ctx(engine, "p1"),
        )
        self.assertEqual(len(comp1.prepend_effects), 1)

        # Step 2: p2 chooses (cannot pick p2's own permanents or p2_elf)
        prep2 = handler.prepare(comp1.prepend_effects[0], _ctx(engine, "p1"))
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.public_context["chooser"], "p2")
        self.assertNotIn(p2_elf.ref, prep2.request.choice.legal_refs)
        self.assertNotIn(p2_goblin.ref, prep2.request.choice.legal_refs)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep2.continuation_effect,
                {"chosen_ref": p2_goblin.ref},
                _ctx(engine, "p2"),
            )
        comp2 = handler.complete(
            prep2.continuation_effect,
            {"chosen_ref": p1_ring.ref},
            _ctx(engine, "p2"),
        )
        self.assertEqual(len(comp2.prepend_effects), 1)

        # Step 3: p3 chooses (cannot pick p1_ring or p2_elf or p3's permanents)
        prep3 = handler.prepare(comp2.prepend_effects[0], _ctx(engine, "p1"))
        self.assertIsNotNone(prep3.request)
        self.assertEqual(prep3.request.public_context["chooser"], "p3")
        self.assertNotIn(p1_ring.ref, prep3.request.choice.legal_refs)
        self.assertNotIn(p2_elf.ref, prep3.request.choice.legal_refs)
        self.assertNotIn(p3_bear.ref, prep3.request.choice.legal_refs)
        comp3 = handler.complete(
            prep3.continuation_effect,
            {"chosen_ref": p2_goblin.ref},
            _ctx(engine, "p3"),
        )
        self.assertEqual(comp3.prepend_effects, ())
        self.assertEqual(len(comp3.intents), 1)

        actor, result = execute_creation_intent(engine, comp3.intents[0])
        self.assertEqual(actor, "p1")
        # Chosen permanents, land, and indestructible permanent survive
        self.assertEqual(land_p1.zone, "battlefield")
        self.assertEqual(p2_elf.zone, "battlefield")
        self.assertEqual(p1_ring.zone, "battlefield")
        self.assertEqual(p2_goblin.zone, "battlefield")
        self.assertEqual(p3_relic.zone, "battlefield")
        # Unchosen destructible nonland permanents destroyed simultaneously
        self.assertEqual(p1_bear.zone, "graveyard")
        self.assertEqual(p3_bear.zone, "graveyard")
        self.assertEqual(set(result["destroyed_refs"]), {p1_bear.ref, p3_bear.ref})
        self.assertEqual(result["indestructible_refs"], [p3_relic.ref])
        self.assertTrue(any(e.code == FORTUNATE_FEW_EVENT for e in engine.state.events))

    def test_fortunate_few_skips_player_with_no_legal_choice_p2_sb_158(self) -> None:
        engine = _create_engine(("p1", "p2"))
        for c in list(engine.state.cards.values()):
            if c.zone == "battlefield":
                c.zone = "library"

        only_perm = _add_card(
            engine,
            object_id="ff2_ring_p2",
            ref="ff2:ring:p2",
            oracle_id=OID_SOL_RING,
            printed_name="Sol Ring",
            owner="p2",
            annotations={"type_line": "Artifact"},
        )
        self.assertEqual(fortunate_few_legal_refs(engine, "p1"), (only_perm.ref,))
        self.assertEqual(fortunate_few_legal_refs(engine, "p2"), ())

        handler = FortunateFewChoiceHandler()
        effect = {
            "op": FORTUNATE_FEW_OP,
            "p2_b4_38_version": 1,
            "_actor": "p1",
            "player": "p1",
            "_source_ref": "ff2:spell",
            "_source_object_id": None,
        }
        prep1 = handler.prepare(effect, _ctx(engine, "p1"))
        comp1 = handler.complete(
            prep1.continuation_effect,
            {"chosen_ref": only_perm.ref},
            _ctx(engine, "p1"),
        )
        # p2 has no legal choice, so completion goes straight to intent
        self.assertEqual(comp1.prepend_effects, ())
        self.assertEqual(len(comp1.intents), 1)
        _actor, result = execute_creation_intent(engine, comp1.intents[0])
        self.assertEqual(only_perm.zone, "battlefield")
        self.assertEqual(result["destroyed_refs"], [])

    def test_kindred_charge_copies_chosen_type_with_haste_and_exiles_end_step_p2_sb_158(self) -> None:
        engine = _create_engine(("p1", "p2"))
        for c in list(engine.state.cards.values()):
            if c.zone == "battlefield":
                c.zone = "library"

        g1 = _add_card(
            engine,
            object_id="kc_g1",
            ref="kc:g1",
            oracle_id=OID_GOBLIN_PIKER,
            printed_name="Goblin Piker",
            owner="p1",
            annotations={"type_line": "Creature — Goblin Warrior"},
        )
        g2 = _add_card(
            engine,
            object_id="kc_g2",
            ref="kc:g2",
            oracle_id=OID_KRENKO,
            printed_name="Krenko, Mob Boss",
            owner="p1",
            annotations={"type_line": "Legendary Creature — Goblin Warrior"},
        )
        elf = _add_card(
            engine,
            object_id="kc_elf",
            ref="kc:elf",
            oracle_id=OID_LLANOWAR_ELVES,
            printed_name="Llanowar Elves",
            owner="p1",
            annotations={"type_line": "Creature — Elf Druid"},
        )
        opp_gob = _add_card(
            engine,
            object_id="kc_opp_g",
            ref="kc:opp_g",
            oracle_id=OID_GOBLIN_PIKER,
            printed_name="Goblin Piker",
            owner="p2",
            annotations={"type_line": "Creature — Goblin Warrior"},
        )

        handler = KindredChargeChoiceHandler()
        effect = {
            "op": KINDRED_CHARGE_OP,
            "p2_b4_38_version": 1,
            "_actor": "p1",
            "player": "p1",
            "_source_ref": "kc:spell",
            "_source_object_id": None,
        }
        prep = handler.prepare(effect, _ctx(engine, "p1"))
        self.assertIsNotNone(prep.request)
        self.assertIn("Goblin", prep.request.choice.legal_values)
        comp = handler.complete(
            prep.continuation_effect,
            {"creature_type": "Goblin"},
            _ctx(engine, "p1"),
        )
        self.assertEqual(len(comp.intents), 1)

        actor, result = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(actor, "p1")
        token_ids = result["tokens_created"]
        self.assertEqual(len(token_ids), 2)
        self.assertEqual(set(result["source_refs"]), {g1.ref, g2.ref})
        self.assertNotIn(elf.ref, result["source_refs"])
        self.assertNotIn(opp_gob.ref, result["source_refs"])

        for tid in token_ids:
            tok = engine.state.cards[tid]
            self.assertEqual(tok.zone, "battlefield")
            self.assertEqual(tok.controller, "p1")
            self.assertIn("haste", [k.casefold() for k in tok.temporary_keywords])
            self.assertIn(
                "haste",
                [k.casefold() for k in tok.annotations.get("granted_keywords", ())],
            )

        # Rider registered on PlayerState.stats
        riders = engine.state.players["p1"].stats.get(KINDRED_CHARGE_RIDERS_STAT)
        self.assertIsInstance(riders, list)
        self.assertEqual(len(riders), 1)
        self.assertTrue(riders[0]["active"])
        self.assertTrue(any(e.code == KINDRED_CHARGE_EVENT for e in engine.state.events))

        # Beginning of next end step queues delayed exile trigger once
        queued = queue_kindred_charge_end_step_triggers(engine)
        self.assertEqual(len(queued), 1)
        self.assertEqual(queue_kindred_charge_end_step_triggers(engine), [])

        trigger_item = engine.state.stack[-1]
        self.assertIsNone(trigger_item.card_object_id)
        exile_effect = trigger_item.context["effects"][0]
        self.assertEqual(exile_effect["op"], KINDRED_CHARGE_EXILE_OP)

        exile_handler = KindredChargeDelayedExileChoiceHandler()
        exile_prep = exile_handler.prepare(exile_effect, _ctx(engine, "p1"))
        self.assertIsNone(exile_prep.request)
        self.assertEqual(len(exile_prep.preparation_intents), 1)

        _actor, exile_res = execute_creation_intent(engine, exile_prep.preparation_intents[0])
        self.assertEqual(set(exile_res["exiled_object_ids"]), set(token_ids))
        for tid in token_ids:
            self.assertEqual(engine.state.cards[tid].zone, "exile")
        # Original creatures remain on battlefield
        self.assertEqual(g1.zone, "battlefield")
        self.assertEqual(g2.zone, "battlefield")
        self.assertTrue(any(e.code == KINDRED_CHARGE_EXILE_EVENT for e in engine.state.events))

    def test_kindred_charge_changeling_and_no_matches_p2_sb_158(self) -> None:
        engine = _create_engine(("p1", "p2"))
        for c in list(engine.state.cards.values()):
            if c.zone == "battlefield":
                c.zone = "library"

        ch = _add_card(
            engine,
            object_id="kc_ch",
            ref="kc:ch",
            oracle_id=OID_AMOEBOID_CHANGELING,
            printed_name="Amoeboid Changeling",
            owner="p1",
            annotations={"type_line": "Creature — Shapeshifter", "changeling": True},
        )
        # Choosing Dragon matches the Changeling
        handler = KindredChargeChoiceHandler()
        prep = handler.prepare(
            {
                "op": KINDRED_CHARGE_OP,
                "p2_b4_38_version": 1,
                "_actor": "p1",
                "player": "p1",
                "_source_ref": "kc:ch_spell",
                "_source_object_id": None,
                "chosen_creature_type": "Dragon",
            },
            _ctx(engine, "p1"),
        )
        self.assertIsNone(prep.request)
        _actor, res = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(len(res["tokens_created"]), 1)
        self.assertEqual(res["source_refs"], [ch.ref])

        # Choosing a type with zero matches (after removing changeling) creates 0 tokens and no active rider
        ch.zone = "graveyard"
        prep_none = handler.prepare(
            {
                "op": KINDRED_CHARGE_OP,
                "p2_b4_38_version": 1,
                "_actor": "p1",
                "player": "p1",
                "_source_ref": "kc:none_spell",
                "_source_object_id": None,
                "chosen_creature_type": "Elephant",
            },
            _ctx(engine, "p1"),
        )
        _actor, res_none = execute_creation_intent(engine, prep_none.preparation_intents[0])
        self.assertEqual(res_none["tokens_created"], [])
        self.assertIsNone(res_none["rider_id"])


if __name__ == "__main__":
    unittest.main()
