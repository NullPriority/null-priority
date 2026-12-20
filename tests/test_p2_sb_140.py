"""Unit tests for P2 Stage B batch ``p2-sb-140`` (``p2-b4-20``).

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
   - Rejects ineligible cast choice (MV > X or non-instant/sorcery)
3. Wire spec & registration sanity checks
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.p2_b4_20_choices import (
    LivingLoreCdaChoiceHandler,
    LivingLoreCombatDamageChoiceHandler,
    LivingLoreEtbExileChoiceHandler,
    MuseVortexChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_b4_20_runtime import (
    LIVING_LORE_CDA_OP,
    LIVING_LORE_COMBAT_OP,
    LIVING_LORE_ETB_OP,
    LIVING_LORE_ORACLE_ID,
    MUSE_VORTEX_OP,
    MUSE_VORTEX_ORACLE_ID,
    LivingLoreCdaIntent,
    LivingLoreCombatDamageIntent,
    LivingLoreEtbExileIntent,
    MuseVortexIntent,
    bind_p2_b4_20_effect,
    living_lore_cda_pt,
    living_lore_exiled_links,
)
from quorune.model import CardInstance, Event, StackItem

# Real pinned-DB oracle IDs
BOLT_OID = "4457ed35-7c10-48c8-9776-456485fdf070"  # Lightning Bolt (Instant, MV 1)
COUNTERSPELL_OID = "cc187110-1148-4090-bbb8-e205694a39f5"  # Counterspell (Instant, MV 2)
DIVINATION_OID = "273b339c-964b-4a18-8eb5-ceb8abcdfd9e"  # Divination (Sorcery, MV 3)
TIME_STRETCH_OID = "72e56963-a9dd-44dc-a4d3-992b4d89dd28"  # Time Stretch (Sorcery, MV 10)
BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"  # Grizzly Bears (Creature, MV 2)
ISLAND_OID = "b2c6aa39-2d2a-459c-a555-fb48ba993373"  # Island (Basic Land, MV 0)


def _make_card(
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    type_line: str,
    mana_value: int,
    owner: str,
    zone: str,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=owner,
        zone=zone,
        marked_damage=0,
        annotations={"type_line": type_line, "mana_value": mana_value},
    )


class _FakeSink:
    def __init__(self, *, seed: int = 12345) -> None:
        self.state = SimpleNamespace(
            config=SimpleNamespace(seed=seed),
            turn_sequence=1,
            turn_order=("p1", "p2"),
            active_player="p1",
            priority_player="p1",
            phase="main1",
            step="main1",
            revision=0,
            players={
                "p1": SimpleNamespace(
                    zones={
                        "library": [],
                        "hand": [],
                        "battlefield": [],
                        "graveyard": [],
                        "exile": [],
                        "command": [],
                    },
                    stats={},
                    in_game=True,
                ),
                "p2": SimpleNamespace(
                    zones={
                        "library": [],
                        "hand": [],
                        "battlefield": [],
                        "graveyard": [],
                        "exile": [],
                        "command": [],
                    },
                    stats={},
                    in_game=True,
                ),
            },
            cards={},
            stack=[],
            events=[],
            annotations=[],
            turn_history=SimpleNamespace(schema_version=1),
        )
        self.actor = "p1"
        self.active_seats = ("p1", "p2")

    def add_card(self, card: CardInstance) -> CardInstance:
        self.state.cards[card.object_id] = card
        if card.zone in self.state.players[card.owner].zones:
            self.state.players[card.owner].zones[card.zone].append(card.object_id)
        return card

    def move_card(
        self,
        object_id: str,
        destination: str,
        *,
        controller: str | None = None,
        reason: str = "",
    ) -> CardInstance:
        card = self.state.cards[object_id]
        old_zone = card.zone
        for seat, pstate in self.state.players.items():
            zone_list = pstate.zones.get(old_zone)
            if isinstance(zone_list, list) and object_id in zone_list:
                zone_list.remove(object_id)
        target_seat = controller or card.owner
        card.zone = destination
        card.controller = target_seat
        if destination in self.state.players[target_seat].zones:
            self.state.players[target_seat].zones[destination].append(object_id)
        return card

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.revision += 1
        self.state.events.append(
            Event(
                event_id=self.state.revision,
                revision=self.state.revision,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=self.state.turn_sequence,
            )
        )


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
        sink = _FakeSink()
        lore = sink.add_card(
            _make_card(
                object_id="101",
                ref="obj:living_lore",
                oracle_id=LIVING_LORE_ORACLE_ID,
                name="Living Lore",
                type_line="Creature — Avatar",
                mana_value=4,
                owner="p1",
                zone="battlefield",
            )
        )
        div = sink.add_card(
            _make_card(
                object_id="102",
                ref="obj:divination",
                oracle_id=DIVINATION_OID,
                name="Divination",
                type_line="Sorcery",
                mana_value=3,
                owner="p1",
                zone="graveyard",
            )
        )
        sink.add_card(
            _make_card(
                object_id="103",
                ref="obj:bears",
                oracle_id=BEARS_OID,
                name="Grizzly Bears",
                type_line="Creature — Bear",
                mana_value=2,
                owner="p1",
                zone="graveyard",
            )
        )

        # Before ETB exile, CDA is 0/0.
        self.assertEqual(living_lore_cda_pt(sink, "p1", lore.ref), (0, 0))

        # Bind & prepare ETB exile replacement.
        item = StackItem(
            ref=lore.ref,
            stack_id="stack:1",
            label="Living Lore",
            kind="triggered",
            controller="p1",
            source_object_id=lore.object_id,
            card_object_id=None,
            context={"effects": []},
        )
        raw_effect = {"op": LIVING_LORE_ETB_OP, "p2_b4_20_version": 1, "player": "$controller"}
        bound = bind_p2_b4_20_effect(sink, item, raw_effect)
        assert bound is not None
        etb_handler = LivingLoreEtbExileChoiceHandler()
        prep = etb_handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        # Only instant/sorcery is offered (not Grizzly Bears).
        self.assertEqual(prep.request.choice.legal_refs, (div.ref,))

        # Invalid choice rejected.
        with self.assertRaises(SemanticChoiceError):
            etb_handler.complete(prep.continuation_effect, sink, {"exiled_card_ref": "obj:bears"})

        completion = etb_handler.complete(
            prep.continuation_effect, sink, {"exiled_card_ref": div.ref}
        )
        actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["outcome"], "exiled")
        self.assertEqual(div.zone, "exile")
        self.assertEqual(len(living_lore_exiled_links(sink, "p1")), 1)

        # CDA now matches Divination's MV (3/3).
        self.assertEqual(living_lore_cda_pt(sink, "p1", lore.ref), (3, 3))
        cda_handler = LivingLoreCdaChoiceHandler()
        cda_prep = cda_handler.prepare(
            {"op": LIVING_LORE_CDA_OP, "p2_b4_20_version": 1, "_actor": "p1", "_source_ref": lore.ref},
            sink,
        )
        self.assertIsNone(cda_prep.request)
        _, cda_details = execute_creation_intent(sink, cda_prep.preparation_intents[0])
        self.assertEqual((cda_details["power"], cda_details["toughness"]), (3, 3))

        # Combat damage trigger: decline sacrifice keeps Living Lore alive.
        combat_handler = LivingLoreCombatDamageChoiceHandler()
        combat_effect = {
            "op": LIVING_LORE_COMBAT_OP,
            "p2_b4_20_version": 1,
            "_actor": "p1",
            "_source_ref": lore.ref,
        }
        combat_prep = combat_handler.prepare(combat_effect, sink)
        self.assertIsNotNone(combat_prep.request)
        decline_comp = combat_handler.complete(
            combat_prep.continuation_effect, sink, {"sacrifice": False}
        )
        _, decline_details = execute_creation_intent(sink, decline_comp.intents[0])
        self.assertFalse(decline_details["sacrificed"])
        self.assertEqual(lore.zone, "battlefield")
        self.assertEqual(div.zone, "exile")

        # Combat damage trigger: sacrifice & cast exiled card free.
        cast_comp = combat_handler.complete(
            combat_prep.continuation_effect,
            sink,
            {"sacrifice": True, "cast_exiled": True},
        )
        _, cast_details = execute_creation_intent(sink, cast_comp.intents[0])
        self.assertTrue(cast_details["sacrificed"])
        self.assertTrue(cast_details["cast_exiled"])
        self.assertEqual(lore.zone, "graveyard")
        self.assertEqual(div.zone, "stack")
        self.assertEqual(len(sink.state.stack), 1)
        self.assertTrue(sink.state.stack[0].context["without_paying_mana_cost"])
        # After leaving exile, CDA reverts to 0/0.
        self.assertEqual(living_lore_cda_pt(sink, "p1", lore.ref), (0, 0))

    def test_living_lore_etb_empty_graveyard_p2_sb_140(self) -> None:
        sink = _FakeSink()
        lore = sink.add_card(
            _make_card(
                object_id="111",
                ref="obj:living_lore_empty",
                oracle_id=LIVING_LORE_ORACLE_ID,
                name="Living Lore",
                type_line="Creature — Avatar",
                mana_value=4,
                owner="p1",
                zone="battlefield",
            )
        )
        handler = LivingLoreEtbExileChoiceHandler()
        prep = handler.prepare(
            {"op": LIVING_LORE_ETB_OP, "p2_b4_20_version": 1, "_actor": "p1", "_source_ref": lore.ref},
            sink,
        )
        self.assertIsNone(prep.request)
        _, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(details["outcome"], "no_card_exiled")
        self.assertEqual(living_lore_cda_pt(sink, "p1", lore.ref), (0, 0))

    def test_muse_vortex_exile_cast_hand_and_bottom_p2_sb_140(self) -> None:
        sink = _FakeSink(seed=42)
        # Library bottom-to-top: [bottom_filler, time_stretch(10), bears(2), counterspell(2), bolt(1), island(0)]
        bottom_filler = sink.add_card(
            _make_card(
                object_id="200",
                ref="obj:filler",
                oracle_id=ISLAND_OID,
                name="Island",
                type_line="Basic Land — Island",
                mana_value=0,
                owner="p1",
                zone="library",
            )
        )
        time_stretch = sink.add_card(
            _make_card(
                object_id="201",
                ref="obj:time_stretch",
                oracle_id=TIME_STRETCH_OID,
                name="Time Stretch",
                type_line="Sorcery",
                mana_value=10,
                owner="p1",
                zone="library",
            )
        )
        bears = sink.add_card(
            _make_card(
                object_id="202",
                ref="obj:bears",
                oracle_id=BEARS_OID,
                name="Grizzly Bears",
                type_line="Creature — Bear",
                mana_value=2,
                owner="p1",
                zone="library",
            )
        )
        counterspell = sink.add_card(
            _make_card(
                object_id="203",
                ref="obj:counterspell",
                oracle_id=COUNTERSPELL_OID,
                name="Counterspell",
                type_line="Instant",
                mana_value=2,
                owner="p1",
                zone="library",
            )
        )
        bolt = sink.add_card(
            _make_card(
                object_id="204",
                ref="obj:bolt",
                oracle_id=BOLT_OID,
                name="Lightning Bolt",
                type_line="Instant",
                mana_value=1,
                owner="p1",
                zone="library",
            )
        )
        island = sink.add_card(
            _make_card(
                object_id="205",
                ref="obj:island",
                oracle_id=ISLAND_OID,
                name="Island",
                type_line="Basic Land — Island",
                mana_value=0,
                owner="p1",
                zone="library",
            )
        )

        # Resolve Muse Vortex with X=5: top 5 are [island, bolt, counterspell, bears, time_stretch].
        item = StackItem(
            ref="obj:muse_vortex",
            stack_id="stack:mv",
            label="Muse Vortex",
            kind="spell",
            controller="p1",
            source_object_id="299",
            card_object_id=None,
            context={"x_value": 5, "effects": []},
        )
        bound = bind_p2_b4_20_effect(
            sink,
            item,
            {"op": MUSE_VORTEX_OP, "p2_b4_20_version": 1, "player": "$controller"},
        )
        assert bound is not None
        self.assertEqual(bound["x_value"], 5)

        handler = MuseVortexChoiceHandler()
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        # Only instant/sorcery with MV <= 5 are castable (Time Stretch MV 10 excluded).
        self.assertEqual(prep.request.choice.legal_refs, (bolt.ref, counterspell.ref))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, sink, {"cast_ref": time_stretch.ref})

        comp = handler.complete(prep.continuation_effect, sink, {"cast_ref": bolt.ref})
        _, details = execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(details["cast_ref"], bolt.ref)
        self.assertEqual(bolt.zone, "stack")
        self.assertTrue(sink.state.stack[0].context["without_paying_mana_cost"])
        # Uncast instant/sorcery (Counterspell & Time Stretch) go to hand.
        self.assertEqual(counterspell.zone, "hand")
        self.assertEqual(time_stretch.zone, "hand")
        # Non-instant/sorcery (Island & Grizzly Bears) go to bottom of library; filler stays on top.
        self.assertEqual(island.zone, "library")
        self.assertEqual(bears.zone, "library")
        lib = sink.state.players["p1"].zones["library"]
        self.assertEqual(lib[-1], bottom_filler.object_id)
        self.assertEqual(set(lib[:2]), {island.object_id, bears.object_id})

    def test_muse_vortex_x_zero_and_decline_cast_p2_sb_140(self) -> None:
        sink = _FakeSink(seed=7)
        handler = MuseVortexChoiceHandler()
        prep_zero = handler.prepare(
            {
                "op": MUSE_VORTEX_OP,
                "p2_b4_20_version": 1,
                "_actor": "p1",
                "_source_ref": "obj:mv0",
                "x_value": 0,
            },
            sink,
        )
        self.assertIsNone(prep_zero.request)
        _, zdetails = execute_creation_intent(sink, prep_zero.preparation_intents[0])
        self.assertEqual(zdetails["outcome"], "resolved_empty")

        bolt = sink.add_card(
            _make_card(
                object_id="301",
                ref="obj:bolt2",
                oracle_id=BOLT_OID,
                name="Lightning Bolt",
                type_line="Instant",
                mana_value=1,
                owner="p1",
                zone="library",
            )
        )
        prep_dec = handler.prepare(
            {
                "op": MUSE_VORTEX_OP,
                "p2_b4_20_version": 1,
                "_actor": "p1",
                "_source_ref": "obj:mv1",
                "x_value": 1,
            },
            sink,
        )
        self.assertIsNotNone(prep_dec.request)
        comp_dec = handler.complete(prep_dec.continuation_effect, sink, {"cast_ref": ()})
        _, ddetails = execute_creation_intent(sink, comp_dec.intents[0])
        self.assertIsNone(ddetails["cast_ref"])
        self.assertEqual(bolt.zone, "hand")


if __name__ == "__main__":
    unittest.main()
