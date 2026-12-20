"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-140`` (``p2-b4-20``).

Covers:
1. Living Lore (``7c48c341-1d56-4210-9d86-181ebb206098``)
   - ETB replacement exile choice (instant/sorcery from graveyard, skips non-instant/sorcery)
   - ETB auto-continue when graveyard has no instant/sorcery
   - CDA P/T equal to exiled card's mana value (0/0 when none or after leaving exile)
   - Combat damage trigger: decline sacrifice leaves Living Lore on battlefield
   - Combat damage trigger: sacrifice Living Lore and cast exiled card free onto stack
2. Muse Vortex (``0b65dc8d-a8bf-4fa1-a44e-6a3782d18c0f``)
   - X=0 auto-continues with no cards moved
   - Exile top X cards, cast eligible instant/sorcery (MV <= X) free, remaining
     instants/sorceries (including MV > X) go to hand, non-instant/sorcery cards go
     to bottom of library in a deterministic random order
   - Decline to cast puts all exiled instants/sorceries in hand and rest on bottom
   - Rejects ineligible cast choice (MV > X)
3. Wire spec & registration sanity checks
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.bounce_exile_04_choices import (
    LivingLoreCdaChoiceHandler,
    LivingLoreCombatDamageChoiceHandler,
    LivingLoreEtbExileChoiceHandler,
    MuseVortexChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.bounce_exile_living_muse_runtime import (
    LIVING_LORE_CDA_OP,
    LIVING_LORE_COMBAT_OP,
    LIVING_LORE_ETB_OP,
    MUSE_VORTEX_OP,
    LivingLoreCdaIntent,
    LivingLoreCombatDamageIntent,
    LivingLoreEtbExileIntent,
    MuseVortexIntent,
    bind_p2_b4_20_effect,
    living_lore_cda_pt,
    living_lore_exiled_links,
)


def _make_engine(seed: int = 140) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    deck = DeckDefinition(
        "P2 SB140 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Island", 40)],
        ("Isamaru, Hound of Konda",),
    )
    decks = {"P1": deck, "P2": deck}
    return CommanderEngine.create(db, decks, first_player="P1", config=GameConfig(seed=seed))


def _place_card(
    engine: CommanderEngine,
    seat: str,
    oid: str,
    ref: str,
    name: str,
    zone: str,
) -> CardInstance:
    rec = engine.card_db.lookup(name)
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone=zone,
        marked_damage=0,
        annotations={
            "type_line": rec.type_line,
            "mana_value": int(rec.mana_value) if rec.mana_value is not None else 0,
        },
    )
    engine.state.cards[oid] = card
    if zone in engine.state.players[seat].zones:
        engine.state.players[seat].zones[zone].append(oid)
    return card


def _ctx(engine: CommanderEngine, actor: str = "P1") -> SimpleNamespace:
    return SimpleNamespace(
        state=engine.state,
        actor=actor,
        card_db=engine.card_db,
        _effective_card_data=engine._effective_card_data,
    )


def _zone_names(engine: CommanderEngine, seat: str, zone: str) -> list[str]:
    return [
        engine.state.cards[oid].printed_name
        for oid in engine.state.players[seat].zones.get(zone, ())
        if oid in engine.state.cards
    ]


class TestP2Sb140(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_140(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_20.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        names = [h["card_name"] for h in data["handlers"]]
        self.assertEqual(names, ["Living Lore", "Muse Vortex"])
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        ops = set(registry.operations)
        for op in (
            LIVING_LORE_ETB_OP,
            LIVING_LORE_CDA_OP,
            LIVING_LORE_COMBAT_OP,
            MUSE_VORTEX_OP,
        ):
            self.assertIn(op, ops)

        for intent_cls in (
            LivingLoreEtbExileIntent,
            LivingLoreCdaIntent,
            LivingLoreCombatDamageIntent,
            MuseVortexIntent,
        ):
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_living_lore_etb_cda_and_combat_cast_p2_sb_140(self) -> None:
        engine = _make_engine(seed=14001)
        lore = _place_card(engine, "P1", "101", "obj:living_lore", "Living Lore", "battlefield")
        div = _place_card(engine, "P1", "102", "obj:divination", "Divination", "graveyard")
        _place_card(engine, "P1", "103", "obj:bears", "Grizzly Bears", "graveyard")

        # Before ETB exile, CDA is 0/0.
        self.assertEqual(living_lore_cda_pt(engine, "P1", lore.ref), (0, 0))

        # Bind & prepare ETB exile replacement.
        item = StackItem(
            ref=lore.ref,
            stack_id="stack:1",
            label="Living Lore",
            kind="triggered",
            controller="P1",
            source_object_id=lore.object_id,
            card_object_id=None,
            context={"effects": []},
        )
        raw_effect = {"op": LIVING_LORE_ETB_OP, "p2_b4_20_version": 1, "player": "$controller"}
        bound = bind_p2_b4_20_effect(engine, item, raw_effect)
        assert bound is not None
        ctx = _ctx(engine, "P1")
        etb_handler = LivingLoreEtbExileChoiceHandler()
        prep = etb_handler.prepare(bound, ctx)
        self.assertIsNotNone(prep.request)
        # Only instant/sorcery is offered (not Grizzly Bears).
        self.assertEqual(prep.request.choice.legal_refs, (div.ref,))

        # Invalid choice rejected.
        with self.assertRaises(SemanticChoiceError):
            etb_handler.complete(prep.continuation_effect, ctx, {"exiled_card_ref": "obj:bears"})

        completion = etb_handler.complete(
            prep.continuation_effect, ctx, {"exiled_card_ref": div.ref}
        )
        actor, details = execute_creation_intent(engine, completion.intents[0])
        self.assertEqual(actor, "P1")
        self.assertEqual(details["outcome"], "exiled")
        self.assertIn("Divination", _zone_names(engine, "P1", "exile"))
        self.assertEqual(len(living_lore_exiled_links(engine, "P1")), 1)

        # CDA now matches Divination's MV (3/3).
        self.assertEqual(living_lore_cda_pt(engine, "P1", lore.ref), (3, 3))
        cda_handler = LivingLoreCdaChoiceHandler()
        cda_prep = cda_handler.prepare(
            {"op": LIVING_LORE_CDA_OP, "p2_b4_20_version": 1, "_actor": "P1", "_source_ref": lore.ref},
            ctx,
        )
        self.assertIsNone(cda_prep.request)
        _, cda_details = execute_creation_intent(engine, cda_prep.preparation_intents[0])
        self.assertEqual((cda_details["power"], cda_details["toughness"]), (3, 3))

        # Combat damage trigger: decline sacrifice keeps Living Lore alive.
        combat_handler = LivingLoreCombatDamageChoiceHandler()
        combat_effect = {
            "op": LIVING_LORE_COMBAT_OP,
            "p2_b4_20_version": 1,
            "_actor": "P1",
            "_source_ref": lore.ref,
        }
        combat_prep = combat_handler.prepare(combat_effect, ctx)
        self.assertIsNotNone(combat_prep.request)
        decline_comp = combat_handler.complete(
            combat_prep.continuation_effect, ctx, {"sacrifice": False}
        )
        _, decline_details = execute_creation_intent(engine, decline_comp.intents[0])
        self.assertFalse(decline_details["sacrificed"])
        self.assertIn("Living Lore", _zone_names(engine, "P1", "battlefield"))
        self.assertIn("Divination", _zone_names(engine, "P1", "exile"))

        # Combat damage trigger: sacrifice & cast exiled card free.
        cast_comp = combat_handler.complete(
            combat_prep.continuation_effect,
            ctx,
            {"sacrifice": True, "cast_exiled": True},
        )
        _, cast_details = execute_creation_intent(engine, cast_comp.intents[0])
        self.assertTrue(cast_details["sacrificed"])
        self.assertTrue(cast_details["cast_exiled"])
        self.assertIn("Living Lore", _zone_names(engine, "P1", "graveyard"))
        self.assertNotIn("Divination", _zone_names(engine, "P1", "exile"))
        self.assertEqual(len(engine.state.stack), 1)
        self.assertEqual(engine.state.stack[0].label, "Divination")
        self.assertTrue(engine.state.stack[0].context["without_paying_mana_cost"])
        # After leaving exile, CDA reverts to 0/0.
        self.assertEqual(living_lore_cda_pt(engine, "P1", lore.ref), (0, 0))

    def test_living_lore_etb_empty_graveyard_p2_sb_140(self) -> None:
        engine = _make_engine(seed=14002)
        lore = _place_card(
            engine, "P1", "111", "obj:living_lore_empty", "Living Lore", "battlefield"
        )
        handler = LivingLoreEtbExileChoiceHandler()
        prep = handler.prepare(
            {"op": LIVING_LORE_ETB_OP, "p2_b4_20_version": 1, "_actor": "P1", "_source_ref": lore.ref},
            _ctx(engine, "P1"),
        )
        self.assertIsNone(prep.request)
        _, details = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(details["outcome"], "no_card_exiled")
        self.assertEqual(living_lore_cda_pt(engine, "P1", lore.ref), (0, 0))

    def test_muse_vortex_exile_cast_hand_and_bottom_p2_sb_140(self) -> None:
        engine = _make_engine(seed=14003)
        # Clear P1 library to control exact top-5 cards.
        engine.state.players["P1"].zones["library"].clear()
        # Library bottom-to-top: [filler, time_stretch(10), bears(2), counterspell(2), bolt(1), island(0)]
        filler = _place_card(engine, "P1", "200", "obj:filler", "Island", "library")
        time_stretch = _place_card(
            engine, "P1", "201", "obj:time_stretch", "Time Stretch", "library"
        )
        bears = _place_card(engine, "P1", "202", "obj:bears", "Grizzly Bears", "library")
        counterspell = _place_card(
            engine, "P1", "203", "obj:counterspell", "Counterspell", "library"
        )
        bolt = _place_card(engine, "P1", "204", "obj:bolt", "Lightning Bolt", "library")
        island = _place_card(engine, "P1", "205", "obj:island", "Island", "library")

        item = StackItem(
            ref="obj:muse_vortex",
            stack_id="stack:mv",
            label="Muse Vortex",
            kind="spell",
            controller="P1",
            source_object_id="299",
            card_object_id=None,
            context={"x_value": 5, "effects": []},
        )
        bound = bind_p2_b4_20_effect(
            engine,
            item,
            {"op": MUSE_VORTEX_OP, "p2_b4_20_version": 1, "player": "$controller"},
        )
        assert bound is not None
        self.assertEqual(bound["x_value"], 5)

        ctx = _ctx(engine, "P1")
        handler = MuseVortexChoiceHandler()
        prep = handler.prepare(bound, ctx)
        self.assertIsNotNone(prep.request)
        # Only instant/sorcery with MV <= 5 are castable (Time Stretch MV 10 excluded).
        self.assertEqual(prep.request.choice.legal_refs, (bolt.ref, counterspell.ref))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, ctx, {"cast_ref": time_stretch.ref})

        comp = handler.complete(prep.continuation_effect, ctx, {"cast_ref": bolt.ref})
        _, details = execute_creation_intent(engine, comp.intents[0])

        self.assertEqual(details["cast_ref"], bolt.ref)
        self.assertEqual(len(engine.state.stack), 1)
        self.assertEqual(engine.state.stack[0].label, "Lightning Bolt")
        self.assertTrue(engine.state.stack[0].context["without_paying_mana_cost"])
        # Uncast instant/sorcery (Counterspell & Time Stretch) go to hand.
        hand_names = _zone_names(engine, "P1", "hand")
        self.assertIn("Counterspell", hand_names)
        self.assertIn("Time Stretch", hand_names)
        # Non-instant/sorcery (Island & Grizzly Bears) go to bottom; filler stays on top.
        lib_oids = list(engine.state.players["P1"].zones["library"])
        self.assertEqual(len(lib_oids), 3)
        self.assertEqual(lib_oids[-1], filler.object_id)
        bottom_names = {engine.state.cards[oid].printed_name for oid in lib_oids[:2]}
        self.assertEqual(bottom_names, {"Island", "Grizzly Bears"})
        # Silence unused variable check for clarity
        self.assertIsNotNone(bears)
        self.assertIsNotNone(island)

    def test_muse_vortex_x_zero_and_decline_cast_p2_sb_140(self) -> None:
        engine = _make_engine(seed=14004)
        engine.state.players["P1"].zones["library"].clear()
        ctx = _ctx(engine, "P1")
        handler = MuseVortexChoiceHandler()
        prep_zero = handler.prepare(
            {
                "op": MUSE_VORTEX_OP,
                "p2_b4_20_version": 1,
                "_actor": "P1",
                "_source_ref": "obj:mv0",
                "x_value": 0,
            },
            ctx,
        )
        self.assertIsNone(prep_zero.request)
        _, zdetails = execute_creation_intent(engine, prep_zero.preparation_intents[0])
        self.assertEqual(zdetails["outcome"], "resolved_empty")

        _place_card(engine, "P1", "301", "obj:bolt2", "Lightning Bolt", "library")
        prep_dec = handler.prepare(
            {
                "op": MUSE_VORTEX_OP,
                "p2_b4_20_version": 1,
                "_actor": "P1",
                "_source_ref": "obj:mv1",
                "x_value": 1,
            },
            ctx,
        )
        self.assertIsNotNone(prep_dec.request)
        comp_dec = handler.complete(prep_dec.continuation_effect, ctx, {"cast_ref": ()})
        _, ddetails = execute_creation_intent(engine, comp_dec.intents[0])
        self.assertIsNone(ddetails["cast_ref"])
        self.assertIn("Lightning Bolt", _zone_names(engine, "P1", "hand"))


if __name__ == "__main__":
    unittest.main()
