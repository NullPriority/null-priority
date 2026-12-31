"""Focused unit tests for Cabal Therapy and Last Rites semantic handlers."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import unittest

from fake_query_host_support import RecordingCardHost
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.named_card_hand_discard_and_self_discard_strip import (
    CabalTherapyChoiceHandler,
    CabalTherapyFlashbackChoiceHandler,
    LastRitesChoiceHandler,
    NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_CHOICE_HANDLERS,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.named_card_hand_discard_and_self_discard_strip import (
    CABAL_THERAPY_FLASHBACK_OP,
    CABAL_THERAPY_FLASHBACK_STATS_KEY,
    CABAL_THERAPY_OP,
    CABAL_THERAPY_STATS_KEY,
    CabalTherapyIntent,
    LAST_RITES_OP,
    LAST_RITES_STATS_KEY,
    LastRitesIntent,
    bind_named_card_hand_discard_and_self_discard_strip_effect,
    exile_flashback_spell_on_leave_stack,
    execute_named_card_hand_discard_and_self_discard_strip_intent,
)
from stub_state_support import StubCard, StubCardDB, StubCardRecord, StubStackItem as _StubStackItem


StubCardRecord = StubCardRecord


StubCardDB = StubCardDB




@dataclass
class _StubPlayerState:
    zones: dict[str, list[str]]
    stats: dict[str, Any] = field(default_factory=dict)
    eliminated: bool = False
    hexproof: bool = False
    shroud: bool = False


@dataclass
class _StubGameState:
    players: dict[str, _StubPlayerState]
    cards: dict[str, StubCard]
    turn_order: tuple[str, ...]
    active_seats: tuple[str, ...]
    annotations: list[dict[str, Any]] = field(default_factory=list)


class _StubHost(RecordingCardHost):
    def __init__(self, state: _StubGameState, card_db: StubCardDB) -> None:
        super().__init__(state, card_db=card_db, log_attr="events")

    def _effective_card_data(self, card: StubCard) -> dict[str, Any]:
        rec = self.card_db.lookup(card.printed_name)
        type_line = card.type_line or (rec.type_line if rec is not None else "")
        return {
            "name": rec.name if rec is not None else card.printed_name,
            "type_line": type_line,
            "power": rec.power if rec is not None else None,
            "toughness": rec.toughness if rec is not None else None,
            "keywords": list(rec.keywords) if rec is not None else [],
            "colors": list(rec.colors) if rec is not None else [],
        }


def _make_card_db() -> StubCardDB:
    return StubCardDB(
        {
            "Cabal Therapy": StubCardRecord("Cabal Therapy", "Sorcery", "018107d1-ebf7-4657-bc91-c8374af55cc5"),
            "Last Rites": StubCardRecord("Last Rites", "Sorcery", "3196e1f4-7f94-4eb6-ae2b-ed11ba392552"),
            "Lightning Bolt": StubCardRecord("Lightning Bolt", "Instant"),
            "Brainstorm": StubCardRecord("Brainstorm", "Instant"),
            "Swamp": StubCardRecord("Swamp", "Basic Land — Swamp"),
            "Grizzly Bears": StubCardRecord("Grizzly Bears", "Creature — Bear", power="2", toughness="2"),
            "Thoughtseize": StubCardRecord("Thoughtseize", "Sorcery"),
        }
    )


def _make_host(
    seats: tuple[str, ...] = ("p1", "p2"),
    cards: list[StubCard] | None = None,
) -> _StubHost:
    players = {
        seat: _StubPlayerState(
            zones={"hand": [], "graveyard": [], "exile": [], "library": []}
        )
        for seat in seats
    }
    card_map: dict[str, StubCard] = {}
    for card in cards or ():
        card_map[card.object_id] = card
        if card.zone in players[card.owner].zones:
            players[card.owner].zones[card.zone].append(card.object_id)
    state = _StubGameState(
        players=players,
        cards=card_map,
        turn_order=seats,
        active_seats=seats,
    )
    return _StubHost(state, _make_card_db())


def _make_item(
    controller: str = "p1",
    ref: str = "obj-spell",
    label: str = "Cabal Therapy",
    targets: tuple[str, ...] = (),
    context: dict[str, Any] | None = None,
) -> _StubStackItem:
    return _StubStackItem(
        stack_id="stk-1",
        ref=ref,
        controller=controller,
        label=label,
        card_object_id=ref,
        source_object_id=ref,
        targets=targets,
        context=dict(context or {}),
    )


class NamedCardHandDiscardAndSelfDiscardStripTests(unittest.TestCase):
    def test_named_card_choice_handlers_register_cleanly(self) -> None:
        reg = SemanticChoiceRegistry(())
        for handler in NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_CHOICE_HANDLERS:
            reg.register(handler)
        self.assertEqual(
            reg.handler_for_operation(CABAL_THERAPY_OP).operation,
            CABAL_THERAPY_OP,
        )
        self.assertEqual(
            reg.handler_for_operation(CABAL_THERAPY_FLASHBACK_OP).operation,
            CABAL_THERAPY_FLASHBACK_OP,
        )
        self.assertEqual(
            reg.handler_for_operation(LAST_RITES_OP).operation,
            LAST_RITES_OP,
        )

    def test_cabal_therapy_names_on_resolution_reveals_and_discards_all_copies(self) -> None:
        spell = StubCard(object_id="c-ct", ref="c-ct", printed_name="Cabal Therapy", owner="p1", controller="p1", zone="stack", entered_battlefield_turn_sequence=0)
        bolt1 = StubCard(object_id="c-b1", ref="c-b1", printed_name="Lightning Bolt", owner="p2", controller="p2", zone="hand", entered_battlefield_turn_sequence=0)
        bolt2 = StubCard(object_id="c-b2", ref="c-b2", printed_name="Lightning Bolt", owner="p2", controller="p2", zone="hand", entered_battlefield_turn_sequence=0)
        swamp = StubCard(object_id="c-sw", ref="c-sw", printed_name="Swamp", owner="p2", controller="p2", zone="hand", entered_battlefield_turn_sequence=0)
        host = _make_host(("p1", "p2"), [spell, bolt1, bolt2, swamp])
        item = _make_item(controller="p1", ref="c-ct", targets=("p2",))
        handler = CabalTherapyChoiceHandler()

        bound = bind_named_card_hand_discard_and_self_discard_strip_effect(
            host, item, {"op": CABAL_THERAPY_OP}
        )
        self.assertIsNotNone(bound)
        prep = handler.prepare(host, item, bound or {})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.field_name, "chosen_card_name")
        self.assertTrue(prep.request.public_context["atomic_reveal_and_discard"])
        self.assertNotIn("Swamp", prep.request.choice.legal_values)

        comp = handler.complete(
            host, item, prep.continuation_effect, {"chosen_card_name": "Lightning Bolt"}
        )
        self.assertEqual(len(comp.intents), 1)
        result = execute_named_card_hand_discard_and_self_discard_strip_intent(
            host, comp.intents[0]
        )
        self.assertFalse(result["fizzled"])
        self.assertEqual(result["discarded_refs"], ["c-b1", "c-b2"])
        self.assertEqual(len(result["revealed_refs"]), 3)
        self.assertEqual(host.state.players["p2"].zones["hand"], ["c-sw"])
        self.assertEqual(host.state.players["p2"].zones["graveyard"], ["c-b1", "c-b2"])
        self.assertEqual(len(host.state.players["p1"].stats[CABAL_THERAPY_STATS_KEY]), 1)

    def test_cabal_therapy_rejects_land_card_name(self) -> None:
        spell = StubCard(object_id="c-ct", ref="c-ct", printed_name="Cabal Therapy", owner="p1", controller="p1", zone="stack", entered_battlefield_turn_sequence=0)
        swamp = StubCard(object_id="c-sw", ref="c-sw", printed_name="Swamp", owner="p2", controller="p2", zone="hand", entered_battlefield_turn_sequence=0)
        host = _make_host(("p1", "p2"), [spell, swamp])
        item = _make_item(controller="p1", ref="c-ct", targets=("p2",))
        handler = CabalTherapyChoiceHandler()

        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                host,
                item,
                {
                    "op": CABAL_THERAPY_OP,
                    "controller": "p1",
                    "source_ref": "c-ct",
                    "target_player": "p2",
                    "chosen_card_name": "Swamp",
                },
            )

    def test_cabal_therapy_illegal_target_fizzles_without_naming_or_reveal(self) -> None:
        spell = StubCard(object_id="c-ct", ref="c-ct", printed_name="Cabal Therapy", owner="p1", controller="p1", zone="stack", entered_battlefield_turn_sequence=0)
        bolt = StubCard(object_id="c-b1", ref="c-b1", printed_name="Lightning Bolt", owner="p2", controller="p2", zone="hand", entered_battlefield_turn_sequence=0)
        host = _make_host(("p1", "p2"), [spell, bolt])
        host.state.players["p2"].hexproof = True
        item = _make_item(controller="p1", ref="c-ct", targets=("p2",))
        handler = CabalTherapyChoiceHandler()

        prep = handler.prepare(
            host,
            item,
            {
                "op": CABAL_THERAPY_OP,
                "controller": "p1",
                "source_ref": "c-ct",
                "target_player": "p2",
            },
        )
        self.assertIsNone(prep.request)
        result = execute_named_card_hand_discard_and_self_discard_strip_intent(
            host, prep.preparation_intents[0]
        )
        self.assertTrue(result["fizzled"])
        self.assertEqual(result["revealed_refs"], [])
        self.assertEqual(result["discarded_refs"], [])
        self.assertEqual(host.state.players["p2"].zones["hand"], ["c-b1"])

    def test_cabal_therapy_flashback_sacrifices_creature_and_exiles_on_leave_stack(self) -> None:
        spell = StubCard(object_id="c-ct", ref="c-ct", printed_name="Cabal Therapy", owner="p1", controller="p1", zone="graveyard", entered_battlefield_turn_sequence=0)
        bear = StubCard(object_id="c-bear", ref="c-bear", printed_name="Grizzly Bears", owner="p1", controller="p1", zone="battlefield", entered_battlefield_turn_sequence=0)
        bolt = StubCard(object_id="c-b1", ref="c-b1", printed_name="Lightning Bolt", owner="p2", controller="p2", zone="hand", entered_battlefield_turn_sequence=0)
        host = _make_host(("p1", "p2"), [spell, bear, bolt])
        item = _make_item(controller="p1", ref="c-ct")
        fb_handler = CabalTherapyFlashbackChoiceHandler()

        prep = fb_handler.prepare(
            host,
            item,
            {"op": CABAL_THERAPY_FLASHBACK_OP, "controller": "p1", "source_ref": "c-ct"},
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("c-bear",))
        comp = fb_handler.complete(
            host, item, prep.continuation_effect, {"sacrificed_creature_ref": "c-bear"}
        )
        fb_res = execute_named_card_hand_discard_and_self_discard_strip_intent(
            host, comp.intents[0]
        )
        self.assertEqual(fb_res["sacrificed_creature_ref"], "c-bear")
        self.assertEqual(bear.zone, "graveyard")
        self.assertTrue(spell.annotations["cast_with_flashback"])

        # Move to stack and resolve with flashback -> exiled instead of graveyard
        spell.zone = "stack"
        res = execute_named_card_hand_discard_and_self_discard_strip_intent(
            host,
            CabalTherapyIntent(
                controller="p1",
                source_ref="c-ct",
                target_player="p2",
                chosen_card_name="Lightning Bolt",
                cast_with_flashback=True,
            ),
        )
        self.assertTrue(res["exiled_from_flashback"])
        self.assertEqual(spell.zone, "exile")
        self.assertIn("c-ct", host.state.players["p1"].zones["exile"])
        self.assertNotIn("c-ct", host.state.players["p1"].zones["graveyard"])
        self.assertGreaterEqual(
            len(host.state.players["p1"].stats[CABAL_THERAPY_FLASHBACK_STATS_KEY]), 2
        )

    def test_cabal_therapy_flashback_exiles_when_countered(self) -> None:
        spell = StubCard(object_id="c-ct", ref="c-ct", printed_name="Cabal Therapy", owner="p1", controller="p1", zone="stack", entered_battlefield_turn_sequence=0)
        host = _make_host(("p1", "p2"), [spell])
        exile_res = exile_flashback_spell_on_leave_stack(
            host, spell, controller="p1", reason="flashback_countered"
        )
        self.assertEqual(exile_res["destination"], "exile")
        self.assertEqual(spell.zone, "exile")
        self.assertIn("c-ct", host.state.players["p1"].zones["exile"])

    def test_cabal_therapy_flashback_requires_creature_to_sacrifice(self) -> None:
        spell = StubCard(object_id="c-ct", ref="c-ct", printed_name="Cabal Therapy", owner="p1", controller="p1", zone="graveyard", entered_battlefield_turn_sequence=0)
        host = _make_host(("p1", "p2"), [spell])
        item = _make_item(controller="p1", ref="c-ct")
        fb_handler = CabalTherapyFlashbackChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            fb_handler.prepare(
                host,
                item,
                {"op": CABAL_THERAPY_FLASHBACK_OP, "controller": "p1", "source_ref": "c-ct"},
            )

    def test_last_rites_discards_two_and_strips_two_nonland_cards(self) -> None:
        spell = StubCard(object_id="c-lr", ref="c-lr", printed_name="Last Rites", owner="p1", controller="p1", zone="stack", entered_battlefield_turn_sequence=0)
        s1 = StubCard(object_id="c-s1", ref="c-s1", printed_name="Swamp", owner="p1", controller="p1", zone="hand", entered_battlefield_turn_sequence=0)
        s2 = StubCard(object_id="c-s2", ref="c-s2", printed_name="Thoughtseize", owner="p1", controller="p1", zone="hand", entered_battlefield_turn_sequence=0)
        t1 = StubCard(object_id="c-t1", ref="c-t1", printed_name="Lightning Bolt", owner="p2", controller="p2", zone="hand", entered_battlefield_turn_sequence=0)
        t2 = StubCard(object_id="c-t2", ref="c-t2", printed_name="Brainstorm", owner="p2", controller="p2", zone="hand", entered_battlefield_turn_sequence=0)
        t_land = StubCard(object_id="c-tl", ref="c-tl", printed_name="Swamp", owner="p2", controller="p2", zone="hand", entered_battlefield_turn_sequence=0)
        host = _make_host(("p1", "p2"), [spell, s1, s2, t1, t2, t_land])
        item = _make_item(controller="p1", ref="c-lr", label="Last Rites", targets=("p2",))
        handler = LastRitesChoiceHandler()

        prep_self = handler.prepare(
            host,
            item,
            {
                "op": LAST_RITES_OP,
                "controller": "p1",
                "source_ref": "c-lr",
                "target_player": "p2",
            },
        )
        self.assertEqual(prep_self.request.choice.field_name, "self_discard_refs")
        self.assertEqual(prep_self.request.choice.minimum, 0)
        self.assertEqual(prep_self.request.choice.maximum, 2)
        self.assertEqual(prep_self.request.choice.visibility, "actor_private")

        comp_self = handler.complete(
            host,
            item,
            prep_self.continuation_effect,
            {"self_discard_refs": ["c-s1", "c-s2"]},
        )
        prep_target = handler.prepare(host, item, comp_self.prepend_effects[0])
        self.assertEqual(prep_target.request.choice.field_name, "target_discard_refs")
        self.assertEqual(prep_target.request.choice.minimum, 2)
        self.assertEqual(prep_target.request.choice.maximum, 2)
        self.assertNotIn("c-tl", prep_target.request.choice.legal_refs)

        comp_target = handler.complete(
            host,
            item,
            prep_target.continuation_effect,
            {"target_discard_refs": ["c-t1", "c-t2"]},
        )
        result = execute_named_card_hand_discard_and_self_discard_strip_intent(
            host, comp_target.intents[0]
        )
        self.assertEqual(result["self_discarded_refs"], ["c-s1", "c-s2"])
        self.assertEqual(result["target_discarded_refs"], ["c-t1", "c-t2"])
        self.assertEqual(host.state.players["p1"].zones["hand"], [])
        self.assertEqual(host.state.players["p2"].zones["hand"], ["c-tl"])
        self.assertEqual(len(host.state.players["p1"].stats[LAST_RITES_STATS_KEY]), 1)

    def test_last_rites_caps_target_discard_at_available_nonland_count(self) -> None:
        spell = StubCard(object_id="c-lr", ref="c-lr", printed_name="Last Rites", owner="p1", controller="p1", zone="stack", entered_battlefield_turn_sequence=0)
        s1 = StubCard(object_id="c-s1", ref="c-s1", printed_name="Swamp", owner="p1", controller="p1", zone="hand", entered_battlefield_turn_sequence=0)
        s2 = StubCard(object_id="c-s2", ref="c-s2", printed_name="Thoughtseize", owner="p1", controller="p1", zone="hand", entered_battlefield_turn_sequence=0)
        t1 = StubCard(object_id="c-t1", ref="c-t1", printed_name="Lightning Bolt", owner="p2", controller="p2", zone="hand", entered_battlefield_turn_sequence=0)
        t_land = StubCard(object_id="c-tl", ref="c-tl", printed_name="Swamp", owner="p2", controller="p2", zone="hand", entered_battlefield_turn_sequence=0)
        host = _make_host(("p1", "p2"), [spell, s1, s2, t1, t_land])
        result = execute_named_card_hand_discard_and_self_discard_strip_intent(
            host,
            LastRitesIntent(
                controller="p1",
                source_ref="c-lr",
                target_player="p2",
                self_discard_refs=("c-s1", "c-s2"),
                target_discard_refs=("c-t1",),
            ),
        )
        self.assertEqual(result["self_discarded_count"], 2)
        self.assertEqual(result["target_discarded_count"], 1)
        self.assertEqual(host.state.players["p2"].zones["hand"], ["c-tl"])

    def test_last_rites_targeting_self_excludes_already_discarded_cards(self) -> None:
        spell = StubCard(object_id="c-lr", ref="c-lr", printed_name="Last Rites", owner="p1", controller="p1", zone="stack", entered_battlefield_turn_sequence=0)
        c1 = StubCard(object_id="c-1", ref="c-1", printed_name="Lightning Bolt", owner="p1", controller="p1", zone="hand", entered_battlefield_turn_sequence=0)
        c2 = StubCard(object_id="c-2", ref="c-2", printed_name="Brainstorm", owner="p1", controller="p1", zone="hand", entered_battlefield_turn_sequence=0)
        host = _make_host(("p1", "p2"), [spell, c1, c2])
        item = _make_item(controller="p1", ref="c-lr", label="Last Rites", targets=("p1",))
        handler = LastRitesChoiceHandler()

        prep_target = handler.prepare(
            host,
            item,
            {
                "op": LAST_RITES_OP,
                "controller": "p1",
                "source_ref": "c-lr",
                "target_player": "p1",
                "self_discard_refs": ("c-1",),
            },
        )
        self.assertEqual(prep_target.request.choice.legal_refs, ("c-2",))
        comp = handler.complete(
            host,
            item,
            prep_target.continuation_effect,
            {"target_discard_refs": ["c-2"]},
        )
        res = execute_named_card_hand_discard_and_self_discard_strip_intent(
            host, comp.intents[0]
        )
        self.assertEqual(res["self_discarded_refs"], ["c-1"])
        self.assertEqual(res["target_discarded_refs"], ["c-2"])
        self.assertEqual(host.state.players["p1"].zones["hand"], [])

    def test_last_rites_zero_self_discard_still_reveals_hand(self) -> None:
        spell = StubCard(object_id="c-lr", ref="c-lr", printed_name="Last Rites", owner="p1", controller="p1", zone="stack", entered_battlefield_turn_sequence=0)
        t1 = StubCard(object_id="c-t1", ref="c-t1", printed_name="Lightning Bolt", owner="p2", controller="p2", zone="hand", entered_battlefield_turn_sequence=0)
        host = _make_host(("p1", "p2"), [spell, t1])
        res = execute_named_card_hand_discard_and_self_discard_strip_intent(
            host,
            LastRitesIntent(
                controller="p1",
                source_ref="c-lr",
                target_player="p2",
                self_discard_refs=(),
                target_discard_refs=(),
            ),
        )
        self.assertEqual(res["self_discarded_count"], 0)
        self.assertEqual(res["target_discarded_count"], 0)
        self.assertEqual(res["revealed_refs"], ["c-t1"])

    def test_multiplayer_target_player_selection_includes_all_active_seats(self) -> None:
        spell = StubCard(object_id="c-ct", ref="c-ct", printed_name="Cabal Therapy", owner="p1", controller="p1", zone="stack", entered_battlefield_turn_sequence=0)
        bolt = StubCard(object_id="c-b1", ref="c-b1", printed_name="Lightning Bolt", owner="p3", controller="p3", zone="hand", entered_battlefield_turn_sequence=0)
        host = _make_host(("p1", "p2", "p3"), [spell, bolt])
        item = _make_item(controller="p1", ref="c-ct")
        handler = CabalTherapyChoiceHandler()

        prep = handler.prepare(
            host, item, {"op": CABAL_THERAPY_OP, "controller": "p1", "source_ref": "c-ct"}
        )
        self.assertEqual(prep.request.choice.legal_values, ("p1", "p2", "p3"))
        comp = handler.complete(
            host, item, prep.continuation_effect, {"target_player": "p3"}
        )
        self.assertEqual(comp.prepend_effects[0]["target_player"], "p3")

    def test_last_rites_rejects_land_in_target_discard(self) -> None:
        spell = StubCard(object_id="c-lr", ref="c-lr", printed_name="Last Rites", owner="p1", controller="p1", zone="stack", entered_battlefield_turn_sequence=0)
        s1 = StubCard(object_id="c-s1", ref="c-s1", printed_name="Thoughtseize", owner="p1", controller="p1", zone="hand", entered_battlefield_turn_sequence=0)
        t_land = StubCard(object_id="c-tl", ref="c-tl", printed_name="Swamp", owner="p2", controller="p2", zone="hand", entered_battlefield_turn_sequence=0)
        t1 = StubCard(object_id="c-t1", ref="c-t1", printed_name="Lightning Bolt", owner="p2", controller="p2", zone="hand", entered_battlefield_turn_sequence=0)
        host = _make_host(("p1", "p2"), [spell, s1, t_land, t1])
        item = _make_item(controller="p1", ref="c-lr", label="Last Rites", targets=("p2",))
        handler = LastRitesChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                host,
                item,
                {
                    "op": LAST_RITES_OP,
                    "controller": "p1",
                    "source_ref": "c-lr",
                    "target_player": "p2",
                    "self_discard_refs": ("c-s1",),
                    "target_discard_refs": ("c-tl",),
                },
            )


if __name__ == "__main__":
    unittest.main()
