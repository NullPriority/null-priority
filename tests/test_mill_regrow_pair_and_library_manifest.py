"""Unit tests for Sudden Reclamation (mill 4, then return a creature card and
a land card from graveyard to hand, non-targeting) and Write into Being (look
privately at top two library cards, manifest one face down as a 2/2 creature,
put the other on the top or bottom of the library).
"""
from __future__ import annotations

import unittest

import pathlib
from dataclasses import dataclass, field
from typing import Any

import pytest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    read_capability_registry_document,
)
from quorune.semantic_choices.mill_regrow_pair_and_library_manifest import (
    MILL_REGROW_AND_MANIFEST_CHOICE_HANDLERS,
    SuddenReclamationChoiceHandler,
    WriteIntoBeingChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.mill_regrow_pair_and_library_manifest import (
    SUDDEN_RECLAMATION_CAPABILITY,
    SUDDEN_RECLAMATION_NAME,
    SUDDEN_RECLAMATION_OP,
    SuddenReclamationMillIntent,
    SuddenReclamationRegrowIntent,
    WRITE_INTO_BEING_CAPABILITY,
    WRITE_INTO_BEING_MANIFEST_KEY,
    WRITE_INTO_BEING_NAME,
    WRITE_INTO_BEING_OP,
    WriteIntoBeingManifestIntent,
    execute_sudden_reclamation_mill,
    execute_sudden_reclamation_regrow,
    execute_write_into_being,
)
from stack_item_support import make_stack_item

PINNED_DB = pathlib.Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)


@dataclass
class _StubCard:
    object_id: str
    ref: str
    name: str
    type_line: str
    owner: str
    controller: str
    zone: str
    face_down: bool = False
    tapped: bool = False


@dataclass
class _StubPlayer:
    zones: dict[str, list[str]] = field(default_factory=dict)
    life: int = 40
    in_game: bool = True


@dataclass
class _StubState:
    players: dict[str, _StubPlayer]
    cards: dict[str, _StubCard]
    active_player: str = "P1"
    turn_sequence: int = 1
    revision: int = 1
    phase: str = "main1"
    step: str = "main1"


class _StubSink:
    def __init__(self, state: _StubState) -> None:
        self.state = state
        self.logs: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logs.append((actor, code, summary, dict(details)))

    def _effective_card_data(self, card: _StubCard) -> dict[str, Any]:
        return {
            "name": card.name,
            "type_line": card.type_line,
            "face_down": card.face_down,
        }


def _make_card(
    oid: str,
    name: str,
    type_line: str,
    owner: str = "P1",
    zone: str = "library",
) -> _StubCard:
    return _StubCard(
        object_id=oid,
        ref=oid,
        name=name,
        type_line=type_line,
        owner=owner,
        controller=owner,
        zone=zone,
    )


def _make_stack_item(ref: str, name: str, controller: str = "P1") -> StackItem:
    return make_stack_item(
        stack_id=f"stack:{ref}",
        ref=ref,
        controller=controller,
        label=name,
        mana_spent_counts=None,
    )


# ---------------------------------------------------------------------------
# Sudden Reclamation
# ---------------------------------------------------------------------------


def _case_test_sudden_reclamation_compile_and_choice_registration() -> None:
    handlers = load_p2_wire_spec_handlers()
    matched = [h for h in handlers if SUDDEN_RECLAMATION_NAME in h.face_names]
    assert len(matched) == 1

    registry = SemanticChoiceRegistry(())
    for h in MILL_REGROW_AND_MANIFEST_CHOICE_HANDLERS:
        registry.register(h)
    registered = registry.handler_for_operation(SUDDEN_RECLAMATION_OP)
    assert registered.handler_id == SuddenReclamationChoiceHandler().handler_id

    if PINNED_DB.exists():
        db = CardDatabase(str(PINNED_DB))
        cap_reg = CapabilityRegistry(
            read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        )
        ir = compile_oracle_card(db.lookup(SUDDEN_RECLAMATION_NAME), capability_registry=cap_reg)
        assert len(ir.faces[0].nodes) == 1
        assert SUDDEN_RECLAMATION_CAPABILITY in ir.faces[0].nodes[0].capability_dependencies


def _case_test_sudden_reclamation_mills_four_and_regrows_creature_and_land() -> None:
    # Top of library is index -1 (lib_5, lib_4, lib_3, lib_2).
    cards = {
        "lib_1": _make_card("lib_1", "Forest", "Basic Land — Forest"),
        "lib_2": _make_card("lib_2", "Elvish Mystic", "Creature — Elf Druid"),
        "lib_3": _make_card("lib_3", "Grizzly Bears", "Creature — Bear"),
        "lib_4": _make_card("lib_4", "Swamp", "Basic Land — Swamp"),
        "lib_5": _make_card("lib_5", "Giant Growth", "Instant"),
        "gy_c": _make_card("gy_c", "Llanowar Elves", "Creature — Elf Druid", zone="graveyard"),
    }
    state = _StubState(
        players={
            "P1": _StubPlayer(
                zones={
                    "library": ["lib_1", "lib_2", "lib_3", "lib_4", "lib_5"],
                    "graveyard": ["gy_c"],
                    "hand": [],
                }
            ),
            "P2": _StubPlayer(zones={"library": [], "graveyard": [], "hand": []}),
        },
        cards=cards,
    )
    sink = _StubSink(state)
    handler = SuddenReclamationChoiceHandler()
    item = _make_stack_item("sr_1", SUDDEN_RECLAMATION_NAME)

    # First prepare emits mill intent and defers graveyard choices.
    prep_mill = handler.prepare(sink, item, {"op": SUDDEN_RECLAMATION_OP, "controller": "P1", "source_ref": "sr_1"})
    assert prep_mill.request is None
    assert len(prep_mill.preparation_intents) == 1
    mill_res = execute_sudden_reclamation_mill(sink, prep_mill.preparation_intents[0])
    assert mill_res["milled_refs"] == ("lib_5", "lib_4", "lib_3", "lib_2")
    assert state.players["P1"].zones["library"] == ["lib_1"]

    # After mill, creature choice includes newly milled creatures.
    prep_c = handler.prepare(sink, item, dict(prep_mill.continuation_effect))
    assert prep_c.request is not None
    assert set(prep_c.request.choice.legal_refs) == {"gy_c", "lib_3", "lib_2"}
    comp_c = handler.complete(sink, item, prep_c.continuation_effect, {"creature_ref": "lib_3"})
    assert comp_c.prepend_effects

    # Land choice includes newly milled land lib_4.
    prep_l = handler.prepare(sink, item, dict(comp_c.prepend_effects[0]))
    assert prep_l.request is not None
    assert prep_l.request.choice.legal_refs == ("lib_4",)
    comp_l = handler.complete(sink, item, prep_l.continuation_effect, {"land_ref": "lib_4"})
    assert len(comp_l.intents) == 1

    res = execute_sudden_reclamation_regrow(sink, comp_l.intents[0])
    assert res["returned_refs"] == ("lib_3", "lib_4")
    assert state.players["P1"].zones["hand"] == ["lib_3", "lib_4"]


def _case_test_sudden_reclamation_returns_newly_milled_cards() -> None:
    cards = {
        "m1": _make_card("m1", "Dryad Arbor", "Land Creature — Forest Dryad"),
        "m2": _make_card("m2", "Island", "Basic Land — Island"),
    }
    state = _StubState(
        players={"P1": _StubPlayer(zones={"library": ["m2", "m1"], "graveyard": [], "hand": []})},
        cards=cards,
    )
    sink = _StubSink(state)
    mill_res = execute_sudden_reclamation_mill(
        sink, SuddenReclamationMillIntent(controller="P1", source_ref="sr_2", count=4)
    )
    assert mill_res["milled_refs"] == ("m1", "m2")
    regrow_res = execute_sudden_reclamation_regrow(
        sink,
        SuddenReclamationRegrowIntent(
            controller="P1",
            source_ref="sr_2",
            creature_ref="m1",
            land_ref="m2",
            milled_refs=mill_res["milled_refs"],
        ),
    )
    assert regrow_res["returned_refs"] == ("m1", "m2")


def _case_test_sudden_reclamation_handles_missing_land_or_creature_and_short_library() -> None:
    # Only a creature card in graveyard, no land card, and library has only 1 card.
    cards = {
        "only_c": _make_card("only_c", "Runeclaw Bear", "Creature — Bear"),
    }
    state = _StubState(
        players={"P1": _StubPlayer(zones={"library": ["only_c"], "graveyard": [], "hand": []})},
        cards=cards,
    )
    sink = _StubSink(state)
    mill_res = execute_sudden_reclamation_mill(
        sink, SuddenReclamationMillIntent(controller="P1", source_ref="sr_3", count=4)
    )
    assert mill_res["milled_count"] == 1
    assert state.players["P1"].zones["library"] == []

    handler = SuddenReclamationChoiceHandler()
    item = _make_stack_item("sr_3", SUDDEN_RECLAMATION_NAME)
    prep = handler.prepare(
        sink,
        item,
        {"op": SUDDEN_RECLAMATION_OP, "controller": "P1", "source_ref": "sr_3", "milled": True},
    )
    assert prep.request is not None
    assert prep.request.choice.legal_refs == ("only_c",)
    comp = handler.complete(sink, item, prep.continuation_effect, {"creature_ref": "only_c"})
    assert len(comp.intents) == 1
    res = execute_sudden_reclamation_regrow(sink, comp.intents[0])
    assert res["returned_creature_ref"] == "only_c"
    assert res["returned_land_ref"] == ""


def _case_test_sudden_reclamation_only_affects_controller_graveyard() -> None:
    cards = {
        "opp_c": _make_card("opp_c", "Runeclaw Bear", "Creature — Bear", owner="P2", zone="graveyard"),
        "opp_l": _make_card("opp_l", "Forest", "Basic Land — Forest", owner="P2", zone="graveyard"),
    }
    state = _StubState(
        players={
            "P1": _StubPlayer(zones={"library": [], "graveyard": [], "hand": []}),
            "P2": _StubPlayer(zones={"library": [], "graveyard": ["opp_c", "opp_l"], "hand": []}),
        },
        cards=cards,
    )
    sink = _StubSink(state)
    handler = SuddenReclamationChoiceHandler()
    item = _make_stack_item("sr_4", SUDDEN_RECLAMATION_NAME)
    prep = handler.prepare(
        sink,
        item,
        {"op": SUDDEN_RECLAMATION_OP, "controller": "P1", "source_ref": "sr_4", "milled": True},
    )
    assert prep.request is None
    assert prep.auto_continue is not None


def _case_test_sudden_reclamation_rejects_same_card_as_both_and_illegal_refs() -> None:
    cards = {
        "dryad": _make_card("dryad", "Dryad Arbor", "Land Creature — Forest Dryad", zone="graveyard"),
        "spell": _make_card("spell", "Lightning Bolt", "Instant", zone="graveyard"),
    }
    state = _StubState(
        players={"P1": _StubPlayer(zones={"library": [], "graveyard": ["dryad", "spell"], "hand": []})},
        cards=cards,
    )
    sink = _StubSink(state)
    with pytest.raises(SemanticNodeError):
        execute_sudden_reclamation_regrow(
            sink,
            SuddenReclamationRegrowIntent(
                controller="P1", source_ref="sr_5", creature_ref="dryad", land_ref="dryad"
            ),
        )
    with pytest.raises(SemanticNodeError):
        execute_sudden_reclamation_regrow(
            sink,
            SuddenReclamationRegrowIntent(
                controller="P1", source_ref="sr_5", creature_ref="spell"
            ),
        )


def _case_test_sudden_reclamation_public_context_clean() -> None:
    cards = {
        "c1": _make_card("c1", "Grizzly Bears", "Creature — Bear", zone="graveyard"),
    }
    state = _StubState(
        players={"P1": _StubPlayer(zones={"library": [], "graveyard": ["c1"], "hand": []})},
        cards=cards,
    )
    sink = _StubSink(state)
    handler = SuddenReclamationChoiceHandler()
    item = _make_stack_item("sr_6", SUDDEN_RECLAMATION_NAME)
    prep = handler.prepare(
        sink,
        item,
        {"op": SUDDEN_RECLAMATION_OP, "controller": "P1", "source_ref": "sr_6", "milled": True},
    )
    assert prep.request is not None
    assert prep.request.public_context["card"] == SUDDEN_RECLAMATION_NAME


# ---------------------------------------------------------------------------
# Write into Being
# ---------------------------------------------------------------------------


def _case_test_write_into_being_compile_and_choice_registration() -> None:
    handlers = load_p2_wire_spec_handlers()
    matched = [h for h in handlers if WRITE_INTO_BEING_NAME in h.face_names]
    assert len(matched) == 1

    registry = SemanticChoiceRegistry(())
    for h in MILL_REGROW_AND_MANIFEST_CHOICE_HANDLERS:
        registry.register(h)
    registered = registry.handler_for_operation(WRITE_INTO_BEING_OP)
    assert registered.handler_id == WriteIntoBeingChoiceHandler().handler_id

    if PINNED_DB.exists():
        db = CardDatabase(str(PINNED_DB))
        cap_reg = CapabilityRegistry(
            read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        )
        ir = compile_oracle_card(db.lookup(WRITE_INTO_BEING_NAME), capability_registry=cap_reg)
        assert len(ir.faces[0].nodes) == 1
        assert WRITE_INTO_BEING_CAPABILITY in ir.faces[0].nodes[0].capability_dependencies


def _case_test_write_into_being_manifests_one_and_puts_other_top_or_bottom() -> None:
    cards = {
        "bottom_c": _make_card("bottom_c", "Island", "Basic Land — Island"),
        "second_c": _make_card("second_c", "Air Elemental", "Creature — Elemental"),
        "top_c": _make_card("top_c", "Cancel", "Instant"),
    }
    state = _StubState(
        players={
            "P1": _StubPlayer(
                zones={"library": ["bottom_c", "second_c", "top_c"], "battlefield": []}
            )
        },
        cards=cards,
    )
    sink = _StubSink(state)
    handler = WriteIntoBeingChoiceHandler()
    item = _make_stack_item("wib_1", WRITE_INTO_BEING_NAME)

    prep_m = handler.prepare(sink, item, {"op": WRITE_INTO_BEING_OP, "controller": "P1", "source_ref": "wib_1"})
    assert prep_m.request is not None
    assert set(prep_m.request.choice.legal_refs) == {"top_c", "second_c"}
    comp_m = handler.complete(sink, item, prep_m.continuation_effect, {"manifest_ref": "second_c"})
    assert comp_m.prepend_effects

    prep_p = handler.prepare(sink, item, dict(comp_m.prepend_effects[0]))
    assert prep_p.request is not None
    assert tuple(prep_p.request.choice.legal_values) == ("top", "bottom")
    comp_p = handler.complete(sink, item, prep_p.continuation_effect, {"other_placement": "bottom"})
    assert len(comp_p.intents) == 1

    res = execute_write_into_being(sink, comp_p.intents[0])
    assert res["manifested"] is True
    assert res["other_placement"] == "bottom"
    assert cards["second_c"].zone == "battlefield"
    assert cards["second_c"].face_down is True
    assert cards["second_c"].tapped is False
    assert state.players["P1"].zones["library"] == ["top_c", "bottom_c"]

    snap = getattr(state, WRITE_INTO_BEING_MANIFEST_KEY)["second_c"]
    assert snap["face_down_reason"] == "manifest"
    assert snap["power"] == 2
    assert snap["toughness"] == 2
    assert snap["name"] == ""
    assert snap["mana_value"] == 0
    assert snap["colors"] == ()
    assert snap["types"] == ("creature",)


def _case_test_write_into_being_single_card_and_empty_library() -> None:
    # Empty library
    state_empty = _StubState(
        players={"P1": _StubPlayer(zones={"library": [], "battlefield": []})},
        cards={},
    )
    handler = WriteIntoBeingChoiceHandler()
    item = _make_stack_item("wib_2", WRITE_INTO_BEING_NAME)
    prep_e = handler.prepare(_StubSink(state_empty), item, {"op": WRITE_INTO_BEING_OP, "controller": "P1", "source_ref": "wib_2"})
    assert prep_e.request is None
    assert prep_e.auto_continue is not None
    comp_e = handler.complete(_StubSink(state_empty), item, prep_e.continuation_effect, None)
    assert comp_e.intents == ()

    # Single card library
    only = _make_card("only_lib", "Forest", "Basic Land — Forest")
    state_one = _StubState(
        players={"P1": _StubPlayer(zones={"library": ["only_lib"], "battlefield": []})},
        cards={"only_lib": only},
    )
    sink_one = _StubSink(state_one)
    prep_1 = handler.prepare(sink_one, item, {"op": WRITE_INTO_BEING_OP, "controller": "P1", "source_ref": "wib_2"})
    assert prep_1.request is None
    comp_1 = handler.complete(sink_one, item, prep_1.continuation_effect, None)
    assert len(comp_1.intents) == 1
    execute_write_into_being(sink_one, comp_1.intents[0])
    assert only.zone == "battlefield"
    assert only.face_down is True
    assert state_one.players["P1"].zones["library"] == []


def _case_test_write_into_being_hides_card_identities_and_slot_from_opponents() -> None:
    cards = {
        "c_top": _make_card("c_top", "Secret Dragon", "Creature — Dragon"),
        "c_sec": _make_card("c_sec", "Secret Land", "Basic Land — Mountain"),
    }
    state = _StubState(
        players={"P1": _StubPlayer(zones={"library": ["c_sec", "c_top"], "battlefield": []})},
        cards=cards,
    )
    sink = _StubSink(state)
    handler = WriteIntoBeingChoiceHandler()
    item = _make_stack_item("wib_3", WRITE_INTO_BEING_NAME)
    prep = handler.prepare(sink, item, {"op": WRITE_INTO_BEING_OP, "controller": "P1", "source_ref": "wib_3"})
    assert prep.request is not None
    public_text = repr(prep.request.public_context)
    assert "c_top" not in public_text
    assert "c_sec" not in public_text
    assert "Secret" not in public_text

    res = execute_write_into_being(
        sink,
        WriteIntoBeingManifestIntent(
            controller="P1",
            source_ref="wib_3",
            manifest_ref="c_top",
            other_ref="c_sec",
            other_placement="top",
            looked_count=2,
        ),
    )
    res_text = repr(res)
    assert "c_top" not in res_text
    assert "c_sec" not in res_text
    assert "Secret" not in res_text


def _case_test_write_into_being_rejects_illegal_ref_and_invalid_placement() -> None:
    cards = {
        "a": _make_card("a", "Island", "Basic Land — Island"),
        "b": _make_card("b", "Plains", "Basic Land — Plains"),
        "c": _make_card("c", "Swamp", "Basic Land — Swamp"),
    }
    state = _StubState(
        players={"P1": _StubPlayer(zones={"library": ["c", "b", "a"], "battlefield": []})},
        cards=cards,
    )
    sink = _StubSink(state)
    with pytest.raises(SemanticNodeError):
        execute_write_into_being(
            sink,
            WriteIntoBeingManifestIntent(
                controller="P1",
                source_ref="wib_4",
                manifest_ref="c",
                other_ref="a",
                other_placement="top",
                looked_count=2,
            ),
        )
    with pytest.raises(SemanticNodeError):
        execute_write_into_being(
            sink,
            WriteIntoBeingManifestIntent(
                controller="P1",
                source_ref="wib_4",
                manifest_ref="a",
                other_ref="b",
                other_placement="middle",
                looked_count=2,
            ),
        )
    handler = WriteIntoBeingChoiceHandler()
    item = _make_stack_item("wib_4", WRITE_INTO_BEING_NAME)
    with pytest.raises(SemanticChoiceError):
        handler.complete(
            sink,
            item,
            {
                "op": WRITE_INTO_BEING_OP,
                "controller": "P1",
                "source_ref": "wib_4",
                "looked_refs": ("a", "b"),
                "manifest_ref": "a",
                "other_ref": "b",
            },
            {"other_placement": "sideways"},
        )


class TestMillRegrowPairAndLibraryManifestTests(unittest.TestCase):
    def test_sudden_reclamation_compile_and_choice_registration(self) -> None:
        _case_test_sudden_reclamation_compile_and_choice_registration()
    def test_sudden_reclamation_mills_four_and_regrows_creature_and_land(self) -> None:
        _case_test_sudden_reclamation_mills_four_and_regrows_creature_and_land()
    def test_sudden_reclamation_returns_newly_milled_cards(self) -> None:
        _case_test_sudden_reclamation_returns_newly_milled_cards()
    def test_sudden_reclamation_handles_missing_land_or_creature_and_short_library(self) -> None:
        _case_test_sudden_reclamation_handles_missing_land_or_creature_and_short_library()
    def test_sudden_reclamation_only_affects_controller_graveyard(self) -> None:
        _case_test_sudden_reclamation_only_affects_controller_graveyard()
    def test_sudden_reclamation_rejects_same_card_as_both_and_illegal_refs(self) -> None:
        _case_test_sudden_reclamation_rejects_same_card_as_both_and_illegal_refs()
    def test_sudden_reclamation_public_context_clean(self) -> None:
        _case_test_sudden_reclamation_public_context_clean()
    def test_write_into_being_compile_and_choice_registration(self) -> None:
        _case_test_write_into_being_compile_and_choice_registration()
    def test_write_into_being_manifests_one_and_puts_other_top_or_bottom(self) -> None:
        _case_test_write_into_being_manifests_one_and_puts_other_top_or_bottom()
    def test_write_into_being_single_card_and_empty_library(self) -> None:
        _case_test_write_into_being_single_card_and_empty_library()
    def test_write_into_being_hides_card_identities_and_slot_from_opponents(self) -> None:
        _case_test_write_into_being_hides_card_identities_and_slot_from_opponents()
    def test_write_into_being_rejects_illegal_ref_and_invalid_placement(self) -> None:
        _case_test_write_into_being_rejects_illegal_ref_and_invalid_placement()
