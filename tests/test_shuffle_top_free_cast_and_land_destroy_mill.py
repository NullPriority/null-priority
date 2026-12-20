"""Tests for Unexpected Results (shuffle library, reveal top card, cast nonland
without paying mana cost or put land onto battlefield and return spell directly
to owner's hand) and Destroy the Evidence (destroy target land, its controller
reveals until a land card and puts those cards into their graveyard).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import unittest

from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.shuffle_top_free_cast_and_land_destroy_mill import (
    DestroyTheEvidenceChoiceHandler,
    SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_CHOICE_HANDLERS,
    UnexpectedResultsChoiceHandler,
    register_shuffle_top_free_cast_and_land_destroy_mill_choices,
)
from quorune.semantic_runtime.shuffle_top_free_cast_and_land_destroy_mill import (
    DESTROY_THE_EVIDENCE_OP,
    DESTROY_THE_EVIDENCE_STATS_KEY,
    DestroyTheEvidenceIntent,
    SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_INTENT_TYPES,
    SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_OPS,
    UNEXPECTED_RESULTS_OP,
    UNEXPECTED_RESULTS_STATS_KEY,
    UnexpectedResultsIntent,
    bind_shuffle_top_free_cast_and_land_destroy_mill_effect,
    execute_shuffle_top_free_cast_and_land_destroy_mill_intent,
)


@dataclass
class _StubRecord:
    name: str
    type_line: str
    mana_cost: str = ""
    keywords: tuple[str, ...] = ()


@dataclass
class _StubCard:
    object_id: str
    ref: str
    owner: str
    controller: str
    zone: str
    printed_name: str
    record: _StubRecord
    marked_damage: int = 0
    tapped: bool = False
    phased_out: bool = False
    entered_battlefield_turn_sequence: int = 1
    annotations: dict[str, Any] = field(default_factory=dict)
    keywords: tuple[str, ...] = ()


@dataclass
class _StubPlayer:
    seat: str
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "library": [],
            "hand": [],
            "graveyard": [],
            "exile": [],
        }
    )
    stats: dict[str, Any] = field(default_factory=dict)
    life: int = 20


@dataclass
class _StubStackItem:
    stack_id: str
    ref: str
    controller: str
    label: str
    card_object_id: str
    source_object_id: str
    kind: str = "spell"
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: Any = None


@dataclass
class _StubState:
    players: dict[str, _StubPlayer]
    cards: dict[str, _StubCard]
    stack: list[_StubStackItem] = field(default_factory=list)
    annotations: list[dict[str, Any]] = field(default_factory=list)
    turn_sequence: int = 1


class _StubCardDb:
    def __init__(self, state: _StubState) -> None:
        self._state = state

    def lookup(self, name: str) -> _StubRecord | None:
        for card in self._state.cards.values():
            if card.printed_name == name:
                return card.record
        return None


class _StubHost:
    def __init__(self, state: _StubState) -> None:
        self.state = state
        self.card_db = _StubCardDb(state)
        self.log: list[tuple[str, str, str, dict[str, Any]]] = []

    def _effective_card_data(self, card: _StubCard) -> _StubRecord:
        return card.record

    def _type_parts(self, type_line: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
        from quorune.characteristic_evaluation import type_parts

        return type_parts(type_line)

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any],
    ) -> None:
        self.log.append((actor, code, summary, details))


def _make_card(
    oid: str,
    owner: str,
    zone: str,
    name: str,
    type_line: str,
    mana_cost: str = "",
    keywords: tuple[str, ...] = (),
    annotations: dict[str, Any] | None = None,
) -> _StubCard:
    return _StubCard(
        object_id=oid,
        ref=f"ref:{oid}",
        owner=owner,
        controller=owner,
        zone=zone,
        printed_name=name,
        record=_StubRecord(
            name=name,
            type_line=type_line,
            mana_cost=mana_cost,
            keywords=keywords,
        ),
        keywords=keywords,
        annotations=dict(annotations or {}),
    )


class UnexpectedResultsAndDestroyTheEvidenceTests(unittest.TestCase):
    def _build_base_host(self) -> tuple[_StubHost, _StubState]:
        p1 = _StubPlayer(seat="p1")
        p2 = _StubPlayer(seat="p2")
        state = _StubState(players={"p1": p1, "p2": p2}, cards={})
        return _StubHost(state), state

    def test_registry_and_exports_present(self) -> None:
        reg = SemanticChoiceRegistry(())
        register_shuffle_top_free_cast_and_land_destroy_mill_choices(reg)
        self.assertEqual(
            len(SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_CHOICE_HANDLERS), 2
        )
        self.assertIsInstance(
            reg.handler_for_operation(UNEXPECTED_RESULTS_OP),
            UnexpectedResultsChoiceHandler,
        )
        self.assertIsInstance(
            reg.handler_for_operation(DESTROY_THE_EVIDENCE_OP),
            DestroyTheEvidenceChoiceHandler,
        )
        self.assertIn(UNEXPECTED_RESULTS_OP, SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_OPS)
        self.assertIn(DESTROY_THE_EVIDENCE_OP, SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_OPS)
        self.assertEqual(
            SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_INTENT_TYPES,
            (UnexpectedResultsIntent, DestroyTheEvidenceIntent),
        )

    def test_unexpected_results_land_returns_directly_to_hand(self) -> None:
        host, state = self._build_base_host()
        spell = _make_card("ur", "p1", "stack", "Unexpected Results", "Sorcery", "{2}{G}{U}")
        forest = _make_card("f1", "p1", "library", "Forest", "Basic Land — Forest")
        state.cards["ur"] = spell
        state.cards["f1"] = forest
        state.players["p1"].zones["library"] = ["f1"]
        item = _StubStackItem("s1", "ref:ur", "p1", "Unexpected Results", "ur", "ur")
        state.stack.append(item)

        bound = bind_shuffle_top_free_cast_and_land_destroy_mill_effect(
            host, item, {"op": UNEXPECTED_RESULTS_OP, "player": "$controller"}
        )
        handler = UnexpectedResultsChoiceHandler()
        prep = handler.prepare(host, item, bound or {})
        self.assertIsNotNone(prep.request)
        comp = handler.complete(
            host, prep.request, prep.continuation_effect, {"decision": "put_onto_battlefield"}
        )
        _actor, details = execute_shuffle_top_free_cast_and_land_destroy_mill_intent(
            host, comp.intents[0]
        )
        self.assertEqual(forest.zone, "battlefield")
        self.assertEqual(spell.zone, "hand")
        self.assertIn("ur", state.players["p1"].zones["hand"])
        self.assertNotIn("ur", state.players["p1"].zones["graveyard"])
        self.assertEqual(details["spell_destination"], "hand")
        self.assertFalse(details["touched_graveyard"])
        self.assertEqual(len(state.players["p1"].stats[UNEXPECTED_RESULTS_STATS_KEY]), 1)

    def test_unexpected_results_land_declined_goes_to_graveyard(self) -> None:
        host, state = self._build_base_host()
        spell = _make_card("ur", "p1", "stack", "Unexpected Results", "Sorcery", "{2}{G}{U}")
        island = _make_card("i1", "p1", "library", "Island", "Basic Land — Island")
        state.cards["ur"] = spell
        state.cards["i1"] = island
        state.players["p1"].zones["library"] = ["i1"]
        item = _StubStackItem("s1", "ref:ur", "p1", "Unexpected Results", "ur", "ur")
        state.stack.append(item)

        handler = UnexpectedResultsChoiceHandler()
        prep = handler.prepare(host, item, {"op": UNEXPECTED_RESULTS_OP, "controller": "p1", "source_ref": "ref:ur"})
        comp = handler.complete(host, prep.request, prep.continuation_effect, {"decision": "decline"})
        _actor, details = execute_shuffle_top_free_cast_and_land_destroy_mill_intent(
            host, comp.intents[0]
        )
        self.assertEqual(island.zone, "library")
        self.assertEqual(spell.zone, "graveyard")
        self.assertTrue(details["touched_graveyard"])
        self.assertEqual(details["spell_destination"], "graveyard")

    def test_unexpected_results_nonland_cast_free_forces_x_zero_and_blocks_alt_cost(self) -> None:
        host, state = self._build_base_host()
        spell = _make_card("ur", "p1", "stack", "Unexpected Results", "Sorcery", "{2}{G}{U}")
        xspell = _make_card("xs", "p1", "library", "Hydroid Krasis", "Creature — Jellyfish Hydra Beast", "{X}{G}{U}")
        state.cards["ur"] = spell
        state.cards["xs"] = xspell
        state.players["p1"].zones["library"] = ["xs"]
        item = _StubStackItem("s1", "ref:ur", "p1", "Unexpected Results", "ur", "ur")
        state.stack.append(item)

        handler = UnexpectedResultsChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                host,
                item,
                {
                    "op": UNEXPECTED_RESULTS_OP,
                    "controller": "p1",
                    "source_ref": "ref:ur",
                    "revealed_card_ref": "ref:xs",
                    "alternative_cost": "overload",
                },
            )
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                host,
                item,
                {
                    "op": UNEXPECTED_RESULTS_OP,
                    "controller": "p1",
                    "source_ref": "ref:ur",
                    "revealed_card_ref": "ref:xs",
                    "chosen_x": 3,
                },
            )

        prep = handler.prepare(
            host,
            item,
            {
                "op": UNEXPECTED_RESULTS_OP,
                "controller": "p1",
                "source_ref": "ref:ur",
                "revealed_card_ref": "ref:xs",
                "additional_costs": ["kicker"],
                "already_shuffled": True,
            },
        )
        comp = handler.complete(host, prep.request, prep.continuation_effect, {"decision": "cast"})
        _actor, details = execute_shuffle_top_free_cast_and_land_destroy_mill_intent(
            host, comp.intents[0]
        )
        self.assertTrue(details["cast_performed"])
        self.assertTrue(details["ignores_type_timing"])
        self.assertEqual(details["forced_x_value"], 0)
        self.assertEqual(details["additional_costs"], ["kicker"])
        self.assertEqual(xspell.zone, "stack")
        self.assertEqual(spell.zone, "graveyard")

    def test_unexpected_results_uncastable_nonland_stays_on_top(self) -> None:
        host, state = self._build_base_host()
        spell = _make_card("ur", "p1", "stack", "Unexpected Results", "Sorcery", "{2}{G}{U}")
        bolt = _make_card("b1", "p1", "library", "Doom Blade", "Instant", "{1}{B}")
        state.cards["ur"] = spell
        state.cards["b1"] = bolt
        state.players["p1"].zones["library"] = ["b1"]
        item = _StubStackItem("s1", "ref:ur", "p1", "Unexpected Results", "ur", "ur")
        state.stack.append(item)

        handler = UnexpectedResultsChoiceHandler()
        prep = handler.prepare(
            host,
            item,
            {
                "op": UNEXPECTED_RESULTS_OP,
                "controller": "p1",
                "source_ref": "ref:ur",
                "has_legal_targets": False,
                "already_shuffled": True,
            },
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        _actor, details = execute_shuffle_top_free_cast_and_land_destroy_mill_intent(
            host, prep.preparation_intents[0]
        )
        self.assertFalse(details["cast_performed"])
        self.assertEqual(details["cannot_cast_reason"], "no_legal_targets")
        self.assertEqual(bolt.zone, "library")
        self.assertEqual(spell.zone, "graveyard")

    def test_destroy_the_evidence_destroys_land_and_mills_until_land(self) -> None:
        host, state = self._build_base_host()
        land = _make_card("sw", "p2", "battlefield", "Swamp", "Basic Land — Swamp")
        top1 = _make_card("c1", "p2", "library", "Bear", "Creature — Bear", "{1}{G}")
        top2 = _make_card("c2", "p2", "library", "Plains", "Basic Land — Plains")
        bottom = _make_card("c3", "p2", "library", "Opt", "Instant", "{U}")
        for c in (land, top1, top2, bottom):
            state.cards[c.object_id] = c
        # library list is bottom -> top
        state.players["p2"].zones["library"] = ["c3", "c2", "c1"]
        item = _StubStackItem("s2", "ref:dte", "p1", "Destroy the Evidence", "dte", "dte", targets=("ref:sw",))

        bound = bind_shuffle_top_free_cast_and_land_destroy_mill_effect(
            host, item, {"op": DESTROY_THE_EVIDENCE_OP, "player": "$controller"}
        )
        handler = DestroyTheEvidenceChoiceHandler()
        prep = handler.prepare(host, item, bound or {})
        self.assertIsNone(prep.request)
        _actor, details = execute_shuffle_top_free_cast_and_land_destroy_mill_intent(
            host, prep.preparation_intents[0]
        )
        self.assertTrue(details["destroyed"])
        self.assertEqual(land.zone, "graveyard")
        self.assertEqual(details["revealed_refs"], ["ref:c1", "ref:c2"])
        self.assertEqual(details["found_land_ref"], "ref:c2")
        self.assertFalse(details["emptied_library"])
        self.assertEqual(bottom.zone, "library")
        self.assertEqual(state.players["p2"].zones["library"], ["c3"])
        self.assertEqual(len(state.players["p1"].stats[DESTROY_THE_EVIDENCE_STATS_KEY]), 1)

    def test_destroy_the_evidence_no_land_mills_entire_library_and_fizzles_if_illegal(self) -> None:
        host, state = self._build_base_host()
        land = _make_card("sw", "p2", "battlefield", "Swamp", "Basic Land — Swamp")
        c1 = _make_card("c1", "p2", "library", "Bear", "Creature — Bear", "{1}{G}")
        c2 = _make_card("c2", "p2", "library", "Opt", "Instant", "{U}")
        for c in (land, c1, c2):
            state.cards[c.object_id] = c
        state.players["p2"].zones["library"] = ["c2", "c1"]

        _actor, details = execute_shuffle_top_free_cast_and_land_destroy_mill_intent(
            host,
            DestroyTheEvidenceIntent(
                controller="p1",
                source_ref="ref:dte",
                target_land_ref="ref:sw",
            ),
        )
        self.assertTrue(details["destroyed"])
        self.assertTrue(details["emptied_library"])
        self.assertEqual(details["milled_refs"], ["ref:c1", "ref:c2"])
        self.assertEqual(state.players["p2"].zones["library"], [])

        # Illegal target (now in graveyard) fizzles without milling.
        p3 = _StubPlayer(seat="p3")
        state.players["p3"] = p3
        c3 = _make_card("c3", "p3", "library", "Forest", "Basic Land — Forest")
        state.cards["c3"] = c3
        p3.zones["library"] = ["c3"]
        _actor, fizz = execute_shuffle_top_free_cast_and_land_destroy_mill_intent(
            host,
            DestroyTheEvidenceIntent(
                controller="p1",
                source_ref="ref:dte",
                target_land_ref="ref:sw",
            ),
        )
        self.assertTrue(fizz["fizzled"])
        self.assertFalse(fizz["destroyed"])
        self.assertEqual(p3.zones["library"], ["c3"])

    def test_destroy_the_evidence_indestructible_still_mills(self) -> None:
        host, state = self._build_base_host()
        land = _make_card(
            "ds",
            "p2",
            "battlefield",
            "Darksteel Citadel",
            "Artifact Land",
            keywords=("Indestructible",),
        )
        top_land = _make_card("f1", "p2", "library", "Forest", "Basic Land — Forest")
        state.cards["ds"] = land
        state.cards["f1"] = top_land
        state.players["p2"].zones["library"] = ["f1"]

        _actor, details = execute_shuffle_top_free_cast_and_land_destroy_mill_intent(
            host,
            DestroyTheEvidenceIntent(
                controller="p1",
                source_ref="ref:dte",
                target_land_ref="ref:ds",
            ),
        )
        self.assertFalse(details["fizzled"])
        self.assertFalse(details["destroyed"])
        self.assertEqual(land.zone, "battlefield")
        self.assertEqual(details["milled_refs"], ["ref:f1"])
        self.assertEqual(top_land.zone, "graveyard")


if __name__ == "__main__":
    unittest.main()
