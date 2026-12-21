"""Tests for Grave Exchange and Joint Assault semantic runtime, choice handlers,
and P2 wire-spec compilation.
"""
from __future__ import annotations

import unittest

from dataclasses import dataclass, field
from typing import Any

import pytest

from quorune.carddb import CardRecord
from quorune.characteristic_evaluation import type_parts
from quorune.oracle_ir import compile_oracle_card
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.continuous_effect_model import Layer
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.regrow_creature_edict_and_paired_pump_eot import (
    REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_CHOICE_HANDLERS,
    GraveExchangeChoiceHandler,
    JointAssaultChoiceHandler,
)
from quorune.semantic_runtime.regrow_creature_edict_and_paired_pump_eot import (
    GRAVE_EXCHANGE_CAPABILITY,
    GRAVE_EXCHANGE_EVENT,
    GRAVE_EXCHANGE_FIZZLE_EVENT,
    GRAVE_EXCHANGE_OP,
    GRAVE_EXCHANGE_STATS_KEY,
    JOINT_ASSAULT_CAPABILITY,
    JOINT_ASSAULT_EVENT,
    JOINT_ASSAULT_FIZZLE_EVENT,
    JOINT_ASSAULT_OP,
    JOINT_ASSAULT_STATS_KEY,
    REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_INTENT_TYPES,
    REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_OPS,
    GraveExchangeIntent,
    JointAssaultIntent,
    bind_regrow_creature_edict_and_paired_pump_eot_effect,
    can_cast_grave_exchange,
    execute_regrow_creature_edict_and_paired_pump_eot_intent,
    is_grave_exchange_card_target_legal,
    is_grave_exchange_player_target_legal,
    is_joint_assault_target_legal,
    joint_assault_eot_bonus_for,
    legal_battlefield_creature_refs,
    legal_graveyard_creature_refs,
    legal_player_creature_refs,
    paired_partner_ref,
)
from quorune.source_continuity import SourceContinuitySnapshot
from quorune.soulbond_model import SoulbondMember, SoulbondPair
from quorune.continuous_effect_model import ContinuousObjectIdentity


@dataclass
class _StubCard:
    object_id: str
    ref: str
    owner: str
    controller: str
    zone: str
    type_line: str
    printed_name: str = ""
    phased_out: bool = False
    tapped: bool = False
    marked_damage: int = 0
    logical_object_id: str = ""
    source_continuity: Any = None
    entered_battlefield_turn_sequence: int | None = None

    def __post_init__(self) -> None:
        if not self.logical_object_id:
            self.logical_object_id = f"logical:{self.object_id}"


@dataclass
class _StubPlayer:
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "hand": [],
            "graveyard": [],
            "exile": [],
            "library": [],
        }
    )
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubState:
    cards: dict[str, _StubCard] = field(default_factory=dict)
    players: dict[str, _StubPlayer] = field(
        default_factory=lambda: {"p1": _StubPlayer(), "p2": _StubPlayer()}
    )
    annotations: list[dict[str, Any]] = field(default_factory=list)
    soulbond_pairs: tuple[Any, ...] = ()
    turn_sequence: int = 1


@dataclass
class _StubStackItem:
    stack_id: str
    ref: str
    controller: str
    label: str
    kind: str = "spell"
    card_object_id: str = ""
    source_object_id: str = ""
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: dict[str, int] | None = None


class _StubHost:
    def __init__(
        self,
        state: _StubState | None = None,
        active_seats: list[str] | None = None,
    ) -> None:
        self.state = state or _StubState()
        self.active_seats = list(active_seats or ["p1", "p2"])
        self.logs: list[tuple[Any, str, str, dict[str, Any]]] = []

    def _effective_card_data(self, card: Any, *, maximum_layer: Layer | None = None) -> dict[str, Any]:
        return {
            "type_line": getattr(card, "type_line", ""),
            "name": getattr(card, "printed_name", ""),
        }

    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]:
        return type_parts(str(type_line or ""))

    def _log(self, actor: Any, code: str, summary: str, details: dict[str, Any] | None = None, **_: Any) -> None:
        self.logs.append((actor, code, summary, dict(details or {})))


def _add_card(
    host: _StubHost,
    object_id: str,
    owner: str,
    zone: str,
    type_line: str,
    *,
    controller: str | None = None,
    name: str = "",
    phased_out: bool = False,
    with_continuity: bool = False,
) -> _StubCard:
    ctrl = controller or owner
    card = _StubCard(
        object_id=object_id,
        ref=object_id,
        owner=owner,
        controller=ctrl,
        zone=zone,
        type_line=type_line,
        printed_name=name or object_id,
        phased_out=phased_out,
        source_continuity=SourceContinuitySnapshot(1, 0, 0) if with_continuity else None,
    )
    host.state.cards[object_id] = card
    if zone in host.state.players[owner].zones:
        host.state.players[owner].zones[zone].append(object_id)
    return card


def _pair_creatures(host: _StubHost, c1: _StubCard, c2: _StubCard, controller: str = "p1") -> None:
    m1 = SoulbondMember(
        ContinuousObjectIdentity(c1.object_id, c1.logical_object_id),
        c1.source_continuity,
    )
    m2 = SoulbondMember(
        ContinuousObjectIdentity(c2.object_id, c2.logical_object_id),
        c2.source_continuity,
    )
    host.state.soulbond_pairs = (
        SoulbondPair(
            pair_id=f"pair:{c1.object_id}:{c2.object_id}",
            controller=controller,
            first=m1,
            second=m2,
        ),
    )


# ---------------------------------------------------------------------------
# Registration & wire-spec compilation tests
# ---------------------------------------------------------------------------


def _case_test_regrow_edict_and_paired_pump_registry_and_exports() -> None:
    registry = SemanticChoiceRegistry(())
    for handler in REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_CHOICE_HANDLERS:
        registry.register(handler)

    assert registry.handler_for_operation(GRAVE_EXCHANGE_OP).handler_id == GraveExchangeChoiceHandler().handler_id
    assert registry.handler_for_operation(JOINT_ASSAULT_OP).handler_id == JointAssaultChoiceHandler().handler_id
    assert REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_OPS == frozenset({GRAVE_EXCHANGE_OP, JOINT_ASSAULT_OP})
    assert GraveExchangeIntent in REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_INTENT_TYPES
    assert JointAssaultIntent in REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_INTENT_TYPES


def _case_test_grave_exchange_and_joint_assault_wire_specs_compile_exact() -> None:
    handlers = load_p2_wire_spec_handlers()
    ge_handlers = [h for h in handlers if "Grave Exchange" in h.face_names]
    ja_handlers = [h for h in handlers if "Joint Assault" in h.face_names]
    assert len(ge_handlers) == 1
    assert len(ja_handlers) == 1

    ge_record = CardRecord(
        oracle_id="cc7d902e-c86e-4771-ba66-2f63e847cff1",
        name="Grave Exchange",
        mana_cost="{4}{B}{B}",
        mana_value=6.0,
        type_line="Sorcery",
        oracle_text="Return target creature card from your graveyard to your hand. Target player sacrifices a creature of their choice.",
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        colors=("B",),
        color_identity=("B",),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2012-05-04",
        legalities={},
        faces=(),
        raw={},
    )
    ja_record = CardRecord(
        oracle_id="0f719e56-5203-4138-bbe9-6a37b8ac2512",
        name="Joint Assault",
        mana_cost="{G}",
        mana_value=1.0,
        type_line="Instant",
        oracle_text="Target creature gets +2/+2 until end of turn. If it's paired with a creature, that creature also gets +2/+2 until end of turn.",
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        colors=("G",),
        color_identity=("G",),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2012-05-04",
        legalities={},
        faces=(),
        raw={},
    )
    ge_prog = compile_oracle_card(ge_record)
    ja_prog = compile_oracle_card(ja_record)

    ge_nodes = [n for f in ge_prog.faces for n in f.nodes]
    ja_nodes = [n for f in ja_prog.faces for n in f.nodes]
    assert len(ge_nodes) == 1
    assert len(ja_nodes) == 1
    assert GRAVE_EXCHANGE_CAPABILITY in ge_nodes[0].capability_dependencies
    assert JOINT_ASSAULT_CAPABILITY in ja_nodes[0].capability_dependencies
    assert ge_nodes[0].effects[0]["op"] == GRAVE_EXCHANGE_OP
    assert ja_nodes[0].effects[0]["op"] == JOINT_ASSAULT_OP


# ---------------------------------------------------------------------------
# Grave Exchange tests
# ---------------------------------------------------------------------------


def _case_test_grave_exchange_cast_requires_gy_creature_and_allows_empty_board_player() -> None:
    host = _StubHost()
    assert not can_cast_grave_exchange(host, "p1")

    _add_card(host, "gy_sorc", "p1", "graveyard", "Sorcery")
    assert not can_cast_grave_exchange(host, "p1")

    _add_card(host, "gy_creat", "p1", "graveyard", "Creature — Zombie")
    # p2 controls no creatures, yet is still a legal target player.
    assert can_cast_grave_exchange(host, "p1")
    assert is_grave_exchange_player_target_legal(host, "p2")
    assert legal_graveyard_creature_refs(host, "p1") == ("gy_creat",)


def _case_test_grave_exchange_both_targets_legal_returns_card_and_sacrifices_choice() -> None:
    host = _StubHost()
    gy_c = _add_card(host, "gy_zombie", "p1", "graveyard", "Creature — Zombie")
    opp_a = _add_card(host, "opp_bear", "p2", "battlefield", "Creature — Bear")
    _add_card(host, "opp_elf", "p2", "battlefield", "Creature — Elf")

    item = _StubStackItem(
        stack_id="s1",
        ref="stack:ge1",
        controller="p1",
        label="Grave Exchange",
        targets=(gy_c.ref, "p2"),
    )
    effect = bind_regrow_creature_edict_and_paired_pump_eot_effect(
        host, item, {"op": GRAVE_EXCHANGE_OP}
    )
    handler = GraveExchangeChoiceHandler()
    prep = handler.prepare(host, item, effect)

    assert prep.request is not None
    assert prep.request.simultaneous_actors == ("p2",)
    assert set(prep.request.choice.legal_refs) == {"opp_bear", "opp_elf"}

    with pytest.raises(SemanticChoiceError):
        handler.complete(host, item, prep.continuation_effect, {"sacrifice_ref": "opp_bear"}, actor="p1")

    with pytest.raises(SemanticChoiceError):
        handler.complete(host, item, prep.continuation_effect, {"sacrifice_ref": "nonexistent"}, actor="p2")

    comp = handler.complete(
        host, item, prep.continuation_effect, {"sacrifice_ref": opp_a.ref}, actor="p2"
    )
    assert len(comp.intents) == 1
    rec = execute_regrow_creature_edict_and_paired_pump_eot_intent(host, comp.intents[0])

    assert rec["fizzled"] is False
    assert rec["returned_ref"] == gy_c.ref
    assert rec["sacrificed_ref"] == opp_a.ref
    assert gy_c.zone == "hand"
    assert gy_c.object_id in host.state.players["p1"].zones["hand"]
    assert opp_a.zone == "graveyard"
    assert opp_a.object_id in host.state.players["p2"].zones["graveyard"]
    assert host.state.players["p1"].stats[GRAVE_EXCHANGE_STATS_KEY][-1]["returned_ref"] == gy_c.ref
    assert host.logs[-1][1] == GRAVE_EXCHANGE_EVENT


def _case_test_grave_exchange_partial_resolution_only_card_legal() -> None:
    host = _StubHost()
    gy_c = _add_card(host, "gy_imp", "p1", "graveyard", "Creature — Imp")
    item = _StubStackItem(
        stack_id="s2",
        ref="stack:ge2",
        controller="p1",
        label="Grave Exchange",
        targets=(gy_c.ref, "gone_player"),
    )
    effect = bind_regrow_creature_edict_and_paired_pump_eot_effect(
        host, item, {"op": GRAVE_EXCHANGE_OP}
    )
    prep = GraveExchangeChoiceHandler().prepare(host, item, effect)
    assert prep.request is None
    assert prep.auto_continue is not None
    rec = execute_regrow_creature_edict_and_paired_pump_eot_intent(
        host, prep.preparation_intents[0]
    )
    assert rec["fizzled"] is False
    assert rec["returned_ref"] == gy_c.ref
    assert rec["sacrificed_ref"] == ""
    assert gy_c.zone == "hand"


def _case_test_grave_exchange_partial_resolution_only_player_legal() -> None:
    host = _StubHost()
    opp_c = _add_card(host, "opp_ogre", "p2", "battlefield", "Creature — Ogre")
    item = _StubStackItem(
        stack_id="s3",
        ref="stack:ge3",
        controller="p1",
        label="Grave Exchange",
        targets=("exiled_card", "p2"),
    )
    effect = bind_regrow_creature_edict_and_paired_pump_eot_effect(
        host, item, {"op": GRAVE_EXCHANGE_OP}
    )
    handler = GraveExchangeChoiceHandler()
    prep = handler.prepare(host, item, effect)
    assert prep.request is not None
    comp = handler.complete(
        host, item, prep.continuation_effect, {"sacrifice_ref": opp_c.ref}, actor="p2"
    )
    rec = execute_regrow_creature_edict_and_paired_pump_eot_intent(host, comp.intents[0])
    assert rec["fizzled"] is False
    assert rec["returned_ref"] == ""
    assert rec["sacrificed_ref"] == opp_c.ref
    assert opp_c.zone == "graveyard"


def _case_test_grave_exchange_target_player_with_no_creatures_still_returns_gy_card() -> None:
    host = _StubHost()
    gy_c = _add_card(host, "gy_bat", "p1", "graveyard", "Creature — Bat")
    assert legal_player_creature_refs(host, "p2") == ()
    item = _StubStackItem(
        stack_id="s4",
        ref="stack:ge4",
        controller="p1",
        label="Grave Exchange",
        targets=(gy_c.ref, "p2"),
    )
    effect = bind_regrow_creature_edict_and_paired_pump_eot_effect(
        host, item, {"op": GRAVE_EXCHANGE_OP}
    )
    prep = GraveExchangeChoiceHandler().prepare(host, item, effect)
    assert prep.request is None
    assert prep.auto_continue is not None
    rec = execute_regrow_creature_edict_and_paired_pump_eot_intent(
        host, prep.preparation_intents[0]
    )
    assert rec["fizzled"] is False
    assert rec["returned_ref"] == gy_c.ref
    assert rec["sacrificed_ref"] == ""
    assert gy_c.zone == "hand"


def _case_test_grave_exchange_both_targets_illegal_fizzles() -> None:
    host = _StubHost()
    assert not is_grave_exchange_card_target_legal(host, "p1", "missing")
    item = _StubStackItem(
        stack_id="s5",
        ref="stack:ge5",
        controller="p1",
        label="Grave Exchange",
        targets=("missing", "gone_player"),
    )
    effect = bind_regrow_creature_edict_and_paired_pump_eot_effect(
        host, item, {"op": GRAVE_EXCHANGE_OP}
    )
    prep = GraveExchangeChoiceHandler().prepare(host, item, effect)
    assert prep.request is None
    assert prep.auto_continue is not None
    rec = execute_regrow_creature_edict_and_paired_pump_eot_intent(
        host, prep.preparation_intents[0]
    )
    assert rec["fizzled"] is True
    assert host.logs[-1][1] == GRAVE_EXCHANGE_FIZZLE_EVENT


# ---------------------------------------------------------------------------
# Joint Assault tests
# ---------------------------------------------------------------------------


def _case_test_joint_assault_unpaired_creature_gets_plus_two_eot() -> None:
    host = _StubHost()
    c1 = _add_card(host, "elf", "p1", "battlefield", "Creature — Elf")
    assert legal_battlefield_creature_refs(host) == ("elf",)
    item = _StubStackItem(
        stack_id="j1",
        ref="stack:ja1",
        controller="p1",
        label="Joint Assault",
        targets=(c1.ref,),
    )
    effect = bind_regrow_creature_edict_and_paired_pump_eot_effect(
        host, item, {"op": JOINT_ASSAULT_OP}
    )
    prep = JointAssaultChoiceHandler().prepare(host, item, effect)
    assert prep.request is None
    assert prep.auto_continue is not None
    rec = execute_regrow_creature_edict_and_paired_pump_eot_intent(
        host, prep.preparation_intents[0]
    )
    assert rec["fizzled"] is False
    assert rec["pumped_refs"] == [c1.ref]
    assert joint_assault_eot_bonus_for(host, c1.ref) == (2, 2)
    assert host.logs[-1][1] == JOINT_ASSAULT_EVENT


def _case_test_joint_assault_paired_creature_pumps_both_and_locks_at_resolution() -> None:
    host = _StubHost()
    c1 = _add_card(host, "paladin", "p1", "battlefield", "Creature — Human Knight", with_continuity=True)
    c2 = _add_card(host, "bear", "p1", "battlefield", "Creature — Bear", with_continuity=True)
    c3 = _add_card(host, "wolf", "p1", "battlefield", "Creature — Wolf", with_continuity=True)
    _pair_creatures(host, c1, c2, controller="p1")

    assert paired_partner_ref(host, c1) == c2.ref
    item = _StubStackItem(
        stack_id="j2",
        ref="stack:ja2",
        controller="p1",
        label="Joint Assault",
        targets=(c1.ref,),
    )
    effect = bind_regrow_creature_edict_and_paired_pump_eot_effect(
        host, item, {"op": JOINT_ASSAULT_OP}
    )
    prep = JointAssaultChoiceHandler().prepare(host, item, effect)
    assert prep.auto_continue is not None
    rec = execute_regrow_creature_edict_and_paired_pump_eot_intent(
        host, prep.preparation_intents[0]
    )

    assert rec["fizzled"] is False
    assert rec["pumped_refs"] == [c1.ref, c2.ref]
    assert joint_assault_eot_bonus_for(host, c1.ref) == (2, 2)
    assert joint_assault_eot_bonus_for(host, c2.ref) == (2, 2)
    assert joint_assault_eot_bonus_for(host, c3.ref) == (0, 0)

    # Later unpairing and re-pairing with c3 does NOT alter the bonuses.
    _pair_creatures(host, c1, c3, controller="p1")
    assert joint_assault_eot_bonus_for(host, c1.ref) == (2, 2)
    assert joint_assault_eot_bonus_for(host, c2.ref) == (2, 2)
    assert joint_assault_eot_bonus_for(host, c3.ref) == (0, 0)
    assert host.state.players["p1"].stats[JOINT_ASSAULT_STATS_KEY][-1]["duration"] == "until_end_of_turn"


def _case_test_joint_assault_illegal_target_fizzles_and_pumps_neither() -> None:
    host = _StubHost()
    c1 = _add_card(host, "hero", "p1", "graveyard", "Creature — Human", with_continuity=True)
    c2 = _add_card(host, "ally", "p1", "battlefield", "Creature — Elf", with_continuity=True)
    _pair_creatures(host, c1, c2, controller="p1")

    assert not is_joint_assault_target_legal(host, c1.ref)
    item = _StubStackItem(
        stack_id="j3",
        ref="stack:ja3",
        controller="p1",
        label="Joint Assault",
        targets=(c1.ref,),
    )
    effect = bind_regrow_creature_edict_and_paired_pump_eot_effect(
        host, item, {"op": JOINT_ASSAULT_OP}
    )
    prep = JointAssaultChoiceHandler().prepare(host, item, effect)
    assert prep.auto_continue is not None
    rec = execute_regrow_creature_edict_and_paired_pump_eot_intent(
        host, prep.preparation_intents[0]
    )

    assert rec["fizzled"] is True
    assert rec["pumped_refs"] == []
    assert joint_assault_eot_bonus_for(host, c1.ref) == (0, 0)
    assert joint_assault_eot_bonus_for(host, c2.ref) == (0, 0)
    assert host.logs[-1][1] == JOINT_ASSAULT_FIZZLE_EVENT


class TestRegrowCreatureEdictAndPairedPumpEotTests(unittest.TestCase):
    def test_regrow_edict_and_paired_pump_registry_and_exports(self) -> None:
        _case_test_regrow_edict_and_paired_pump_registry_and_exports()
    def test_grave_exchange_and_joint_assault_wire_specs_compile_exact(self) -> None:
        _case_test_grave_exchange_and_joint_assault_wire_specs_compile_exact()
    def test_grave_exchange_cast_requires_gy_creature_and_allows_empty_board_player(self) -> None:
        _case_test_grave_exchange_cast_requires_gy_creature_and_allows_empty_board_player()
    def test_grave_exchange_both_targets_legal_returns_card_and_sacrifices_choice(self) -> None:
        _case_test_grave_exchange_both_targets_legal_returns_card_and_sacrifices_choice()
    def test_grave_exchange_partial_resolution_only_card_legal(self) -> None:
        _case_test_grave_exchange_partial_resolution_only_card_legal()
    def test_grave_exchange_partial_resolution_only_player_legal(self) -> None:
        _case_test_grave_exchange_partial_resolution_only_player_legal()
    def test_grave_exchange_target_player_with_no_creatures_still_returns_gy_card(self) -> None:
        _case_test_grave_exchange_target_player_with_no_creatures_still_returns_gy_card()
    def test_grave_exchange_both_targets_illegal_fizzles(self) -> None:
        _case_test_grave_exchange_both_targets_illegal_fizzles()
    def test_joint_assault_unpaired_creature_gets_plus_two_eot(self) -> None:
        _case_test_joint_assault_unpaired_creature_gets_plus_two_eot()
    def test_joint_assault_paired_creature_pumps_both_and_locks_at_resolution(self) -> None:
        _case_test_joint_assault_paired_creature_pumps_both_and_locks_at_resolution()
    def test_joint_assault_illegal_target_fizzles_and_pumps_neither(self) -> None:
        _case_test_joint_assault_illegal_target_fizzles_and_pumps_neither()
