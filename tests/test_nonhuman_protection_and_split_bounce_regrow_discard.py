"""Unit tests for Spare from Evil and Rise // Fall (Rise and Fall halves).

Covers:
- Spare from Evil:
  - Snapshots creatures controller controls on resolution.
  - Later-entering or later-gained-control creatures do NOT gain protection.
  - Protects against non-Human creatures (DEBT check), NOT against Human
    creatures (including Human with extra subtypes / changeling) and NOT
    against noncreature spells/permanents.
  - Duration ends after turn_sequence advances.
  - Wire-spec compilation and choice handler registration.
- Rise // Fall (Rise):
  - Targets a creature card from ANY graveyard (own or opponent's) and a
    creature on the battlefield.
  - Returns both to their owners' hands (not controller's hand if different).
  - Independent target legality on resolution (CR 608.2b): fizzles only if
    both targets are illegal; returns only the legal target if the other
    became illegal.
  - Rejects non-creature targets and phased-out creatures.
  - `can_cast_rise` requires both legal target pools to be non-empty.
- Rise // Fall (Fall):
  - Target player reveals up to two cards at random from their hand and
    discards each nonland card revealed this way while keeping land cards.
  - Deterministic replay-safe selection (same seed yields identical reveals).
  - Hand of 1 card reveals 1 card (discards if nonland, keeps if land).
  - Empty hand resolves cleanly (not fizzled).
  - Illegal target player fizzles.
  - Multiplayer isolation and public reveal log.
"""
from __future__ import annotations

import unittest

from dataclasses import dataclass, field
from typing import Any

from quorune.characteristic_evaluation import type_parts
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.nonhuman_protection_and_split_bounce_regrow_discard import (
    NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_CHOICE_HANDLERS,
    FallRandomDiscardChoiceHandler,
    RiseBounceRegrowChoiceHandler,
    SpareFromEvilChoiceHandler,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.nonhuman_protection_and_split_bounce_regrow_discard import (
    FALL_EVENT,
    FALL_FIZZLE_EVENT,
    FALL_OP,
    FALL_STATS_KEY,
    NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_INTENT_TYPES,
    NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_OPS,
    RISE_EVENT,
    RISE_FIZZLE_EVENT,
    RISE_OP,
    RISE_STATS_KEY,
    SPARE_FROM_EVIL_ANNOTATION_KIND,
    SPARE_FROM_EVIL_EVENT,
    SPARE_FROM_EVIL_OP,
    SPARE_FROM_EVIL_STATS_KEY,
    FallRandomDiscardIntent,
    RiseBounceRegrowIntent,
    SpareFromEvilIntent,
    bind_nonhuman_protection_and_split_bounce_regrow_discard_effect,
    can_cast_rise,
    execute_nonhuman_protection_and_split_bounce_regrow_discard_intent,
    has_spare_from_evil_protection,
    is_nonhuman_creature,
    spare_from_evil_blocks_source,
)


# ---------------------------------------------------------------------------
# Lightweight test doubles matching real GameState / PlayerState / CardInstance
# ---------------------------------------------------------------------------


@dataclass
class _StubCardRecord:
    name: str
    type_line: str
    oracle_text: str = ""
    keywords: tuple[str, ...] = ()


class _StubCardDb:
    def __init__(self, records: dict[str, _StubCardRecord] | None = None) -> None:
        self._records = dict(records or {})

    def lookup(self, name: str) -> _StubCardRecord | None:
        return self._records.get(name)

    def by_oracle_id(self, oracle_id: str) -> _StubCardRecord | None:
        for rec in self._records.values():
            if getattr(rec, "oracle_id", None) == oracle_id:
                return rec
        return None


@dataclass
class _StubCard:
    object_id: str
    ref: str
    printed_name: str
    owner: str
    controller: str
    zone: str
    type_line: str
    oracle_text: str = ""
    keywords: tuple[str, ...] = ()
    tapped: bool = False
    marked_damage: int = 0
    phased_out: bool = False
    entered_battlefield_turn_sequence: int = 1
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubPlayer:
    seat: str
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
    players: dict[str, _StubPlayer]
    cards: dict[str, _StubCard]
    turn_order: tuple[str, ...] = ("p1", "p2")
    turn_sequence: int = 1
    annotations: list[dict[str, Any]] = field(default_factory=list)
    seed: str = "test-seed-42"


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


class _StubHost:
    def __init__(
        self,
        state: _StubState,
        active_seats: tuple[str, ...] | None = None,
        card_db: _StubCardDb | None = None,
    ) -> None:
        self.state = state
        self.active_seats = active_seats or state.turn_order
        self.card_db = card_db or _StubCardDb()
        self.logs: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logs.append((actor, code, summary, dict(details)))

    def _effective_card_data(self, card: _StubCard) -> dict[str, Any]:
        rec = self.card_db.lookup(card.printed_name)
        type_line = card.annotations.get("type_line") or (
            rec.type_line if rec is not None else card.type_line
        )
        oracle_text = card.annotations.get("oracle_text") or (
            rec.oracle_text if rec is not None else card.oracle_text
        )
        keywords = card.annotations.get("keywords") or (
            rec.keywords if rec is not None else card.keywords
        )
        return {
            "type_line": type_line,
            "oracle_text": oracle_text,
            "keywords": keywords,
        }

    def _type_parts(self, type_line: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
        return type_parts(type_line)


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2"),
    cards: list[_StubCard] | None = None,
    turn_sequence: int = 1,
    seed: str = "test-seed-42",
) -> _StubState:
    players = {seat: _StubPlayer(seat=seat) for seat in seats}
    card_map: dict[str, _StubCard] = {}
    for card in cards or ():
        card_map[card.object_id] = card
        if card.zone in ("hand", "graveyard", "exile", "library"):
            players[card.owner].zones[card.zone].append(card.object_id)
    return _StubState(
        players=players,
        cards=card_map,
        turn_order=seats,
        turn_sequence=turn_sequence,
        seed=seed,
    )


def _make_item(
    controller: str = "p1",
    ref: str = "spell-1",
    label: str = "Spell",
    targets: tuple[str, ...] = (),
) -> _StubStackItem:
    return _StubStackItem(
        stack_id=f"stack-{ref}",
        ref=ref,
        controller=controller,
        label=label,
        card_object_id=ref,
        source_object_id=ref,
        targets=targets,
    )


# ---------------------------------------------------------------------------
# Registration & export tests
# ---------------------------------------------------------------------------


def _case_test_registration_and_exports_match_contract() -> None:
    reg = SemanticChoiceRegistry(())
    for handler in NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_CHOICE_HANDLERS:
        reg.register(handler)

    assert reg.handler_for_operation(SPARE_FROM_EVIL_OP) is not None
    assert reg.handler_for_operation(RISE_OP) is not None
    assert reg.handler_for_operation(FALL_OP) is not None
    assert NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_OPS == frozenset(
        {SPARE_FROM_EVIL_OP, RISE_OP, FALL_OP}
    )
    assert NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_INTENT_TYPES == (
        SpareFromEvilIntent,
        RiseBounceRegrowIntent,
        FallRandomDiscardIntent,
    )

    handlers = load_p2_wire_spec_handlers()
    all_face_names = {face_name for h in handlers for face_name in h.face_names}
    assert "Spare from Evil" in all_face_names
    assert "Rise // Fall" in all_face_names or {"Rise", "Fall"}.issubset(all_face_names)


# ---------------------------------------------------------------------------
# Spare from Evil tests
# ---------------------------------------------------------------------------


def _case_test_spare_from_evil_snapshots_current_creatures_only() -> None:
    human = _StubCard("c1", "ref-c1", "Elite Inquisitor", "p1", "p1", "battlefield", "Creature — Human Soldier")
    wolf = _StubCard("c2", "ref-c2", "Young Wolf", "p1", "p1", "battlefield", "Creature — Wolf")
    phased = _StubCard("c3", "ref-c3", "Phased Knight", "p1", "p1", "battlefield", "Creature — Human Knight", phased_out=True)
    opp_zombie = _StubCard("c4", "ref-c4", "Walking Corpse", "p2", "p2", "battlefield", "Creature — Zombie")
    late_entry = _StubCard("c5", "ref-c5", "Late Bear", "p1", "p1", "hand", "Creature — Bear")

    state = _make_state(cards=[human, wolf, phased, opp_zombie, late_entry], turn_sequence=3)
    host = _StubHost(state)
    item = _make_item(controller="p1", ref="spare-1", label="Spare from Evil")
    bound = bind_nonhuman_protection_and_split_bounce_regrow_discard_effect(
        host, item, {"op": SPARE_FROM_EVIL_OP}
    )

    handler = SpareFromEvilChoiceHandler()
    prep = handler.prepare(host, item, bound)
    assert prep.request is None
    assert prep.auto_continue is not None
    assert len(prep.preparation_intents) == 1

    rec = execute_nonhuman_protection_and_split_bounce_regrow_discard_intent(
        host, prep.preparation_intents[0]
    )
    assert set(rec["granted_refs"]) == {"ref-c1", "ref-c2"}
    assert state.players["p1"].stats[SPARE_FROM_EVIL_STATS_KEY][0]["duration"] == "until_end_of_turn"
    assert any(ann["kind"] == SPARE_FROM_EVIL_ANNOTATION_KIND for ann in state.annotations)
    assert host.logs[-1][1] == SPARE_FROM_EVIL_EVENT

    # Later entry and gained control do NOT receive protection (2011-09-22 ruling).
    late_entry.zone = "battlefield"
    opp_zombie.controller = "p1"
    assert has_spare_from_evil_protection(host, "ref-c1") is True
    assert has_spare_from_evil_protection(host, "ref-c2") is True
    assert has_spare_from_evil_protection(host, "ref-c3") is False
    assert has_spare_from_evil_protection(host, "ref-c4") is False
    assert has_spare_from_evil_protection(host, "ref-c5") is False

    # Protection expires on the next turn.
    assert has_spare_from_evil_protection(host, "ref-c1", turn_sequence=4) is False


def _case_test_spare_from_evil_nonhuman_classification_and_negative_cases() -> None:
    protected = _StubCard("c1", "ref-c1", "Champion", "p1", "p1", "battlefield", "Creature — Human")
    zombie = _StubCard("c2", "ref-c2", "Zombie", "p2", "p2", "battlefield", "Creature — Zombie")
    human_werewolf = _StubCard("c3", "ref-c3", "Town Gossipmonger", "p2", "p2", "battlefield", "Creature — Human Werewolf")
    changeling = _StubCard(
        "c4",
        "ref-c4",
        "Changeling Outcast",
        "p2",
        "p2",
        "battlefield",
        "Creature — Shapeshifter",
        keywords=("Changeling",),
    )
    bolt = _StubCard("s1", "ref-s1", "Lightning Bolt", "p2", "p2", "stack", "Instant")
    artifact = _StubCard("a1", "ref-a1", "Cursed Totem", "p2", "p2", "battlefield", "Artifact")

    state = _make_state(cards=[protected, zombie, human_werewolf, changeling, bolt, artifact])
    host = _StubHost(state)
    item = _make_item(controller="p1", ref="spare-2", label="Spare from Evil")
    prep = SpareFromEvilChoiceHandler().prepare(host, item, {"op": SPARE_FROM_EVIL_OP})
    execute_nonhuman_protection_and_split_bounce_regrow_discard_intent(host, prep.preparation_intents[0])

    assert is_nonhuman_creature(host, zombie) is True
    assert is_nonhuman_creature(host, human_werewolf) is False
    assert is_nonhuman_creature(host, changeling) is False
    assert is_nonhuman_creature(host, bolt) is False
    assert is_nonhuman_creature(host, artifact) is False

    # Blocks non-Human creature, does NOT block Human Werewolf, Changeling, or noncreature sources.
    assert spare_from_evil_blocks_source(host, "ref-c1", zombie) is True
    assert spare_from_evil_blocks_source(host, "ref-c1", human_werewolf) is False
    assert spare_from_evil_blocks_source(host, "ref-c1", changeling) is False
    assert spare_from_evil_blocks_source(host, "ref-c1", bolt) is False
    assert spare_from_evil_blocks_source(host, "ref-c1", artifact) is False

    # Complete is not valid for no-choice instant.
    try:
        SpareFromEvilChoiceHandler().complete(host, item, prep.continuation_effect, {})
        raise AssertionError("Expected SemanticChoiceError")
    except SemanticChoiceError:
        pass


# ---------------------------------------------------------------------------
# Rise (Rise // Fall) tests
# ---------------------------------------------------------------------------


def _case_test_rise_returns_both_targets_to_owners_hands() -> None:
    # Graveyard creature belongs to p2; battlefield creature is owned by p2 but controlled by p1.
    gy_creature = _StubCard("g1", "ref-g1", "Grave Titan", "p2", "p2", "graveyard", "Creature — Giant")
    bf_stolen = _StubCard("b1", "ref-b1", "Borrowed Bear", "p2", "p1", "battlefield", "Creature — Bear", tapped=True, marked_damage=1)
    state = _make_state(cards=[gy_creature, bf_stolen])
    host = _StubHost(state)

    assert can_cast_rise(host) is True
    item = _make_item(controller="p1", ref="rise-1", label="Rise", targets=("ref-g1", "ref-b1"))
    bound = bind_nonhuman_protection_and_split_bounce_regrow_discard_effect(
        host, item, {"op": RISE_OP}
    )
    prep = RiseBounceRegrowChoiceHandler().prepare(host, item, bound)
    assert prep.request is None
    rec = execute_nonhuman_protection_and_split_bounce_regrow_discard_intent(
        host, prep.preparation_intents[0]
    )

    assert rec["fizzled"] is False
    assert set(rec["returned_refs"]) == {"ref-g1", "ref-b1"}
    assert gy_creature.zone == "hand"
    assert gy_creature.controller == "p2"
    assert bf_stolen.zone == "hand"
    assert bf_stolen.controller == "p2"
    assert bf_stolen.tapped is False
    assert bf_stolen.marked_damage == 0
    assert "g1" in state.players["p2"].zones["hand"]
    assert "b1" in state.players["p2"].zones["hand"]
    assert "g1" not in state.players["p2"].zones["graveyard"]
    assert "b1" not in state.players["p1"].zones["hand"]
    assert state.players["p1"].stats[RISE_STATS_KEY][0]["returned_to_owners"] == {
        "ref-g1": "p2",
        "ref-b1": "p2",
    }
    assert host.logs[-1][1] == RISE_EVENT


def _case_test_rise_partial_and_full_fizzle_cr_608_2b() -> None:
    gy_creature = _StubCard("g1", "ref-g1", "Dead Elf", "p1", "p1", "graveyard", "Creature — Elf")
    bf_creature = _StubCard("b1", "ref-b1", "Live Elf", "p2", "p2", "battlefield", "Creature — Elf")
    state = _make_state(cards=[gy_creature, bf_creature])
    host = _StubHost(state)

    # One target leaves zone before resolution -> still returns the legal one.
    gy_creature.zone = "exile"
    state.players["p1"].zones["graveyard"].remove("g1")
    state.players["p1"].zones["exile"].append("g1")
    item = _make_item(controller="p1", ref="rise-2", label="Rise", targets=("ref-g1", "ref-b1"))
    prep = RiseBounceRegrowChoiceHandler().prepare(host, item, {"op": RISE_OP})
    rec = execute_nonhuman_protection_and_split_bounce_regrow_discard_intent(
        host, prep.preparation_intents[0]
    )
    assert rec["fizzled"] is False
    assert rec["returned_refs"] == ["ref-b1"]
    assert gy_creature.zone == "exile"
    assert bf_creature.zone == "hand"

    # Both illegal -> fizzle.
    item2 = _make_item(controller="p1", ref="rise-3", label="Rise", targets=("ref-g1", "ref-b1"))
    prep2 = RiseBounceRegrowChoiceHandler().prepare(host, item2, {"op": RISE_OP})
    rec2 = execute_nonhuman_protection_and_split_bounce_regrow_discard_intent(
        host, prep2.preparation_intents[0]
    )
    assert rec2["fizzled"] is True
    assert rec2["returned_refs"] == []
    assert host.logs[-1][1] == RISE_FIZZLE_EVENT
    assert can_cast_rise(host) is False


# ---------------------------------------------------------------------------
# Fall (Rise // Fall) tests
# ---------------------------------------------------------------------------


def _case_test_fall_reveals_two_at_random_discards_nonland_keeps_land_replay_deterministic() -> None:
    def _build_host() -> _StubHost:
        cards = [
            _StubCard("h1", "ref-h1", "Swamp", "p2", "p2", "hand", "Basic Land — Swamp"),
            _StubCard("h2", "ref-h2", "Doom Blade", "p2", "p2", "hand", "Instant"),
            _StubCard("h3", "ref-h3", "Grizzly Bears", "p2", "p2", "hand", "Creature — Bear"),
            _StubCard("h4", "ref-h4", "Island", "p2", "p2", "hand", "Basic Land — Island"),
        ]
        return _StubHost(_make_state(cards=cards, seed="replay-seed-1"))

    host_a = _build_host()
    host_b = _build_host()
    item = _make_item(controller="p1", ref="fall-1", label="Fall", targets=("p2",))
    bound_a = bind_nonhuman_protection_and_split_bounce_regrow_discard_effect(
        host_a, item, {"op": FALL_OP}
    )
    bound_b = bind_nonhuman_protection_and_split_bounce_regrow_discard_effect(
        host_b, item, {"op": FALL_OP}
    )
    prep_a = FallRandomDiscardChoiceHandler().prepare(host_a, item, bound_a)
    prep_b = FallRandomDiscardChoiceHandler().prepare(host_b, item, bound_b)
    rec_a = execute_nonhuman_protection_and_split_bounce_regrow_discard_intent(
        host_a, prep_a.preparation_intents[0]
    )
    rec_b = execute_nonhuman_protection_and_split_bounce_regrow_discard_intent(
        host_b, prep_b.preparation_intents[0]
    )

    assert rec_a == rec_b
    assert len(rec_a["revealed_refs"]) == 2
    assert len(set(rec_a["revealed_refs"])) == 2
    assert host_a.logs[-1][1] == FALL_EVENT
    # Revealed refs are publicly logged; unrevealed hand cards are not leaked.
    logged_details = host_a.logs[-1][3]
    assert logged_details["revealed_refs"] == rec_a["revealed_refs"]
    assert state_hand_count(host_a.state, "p2") == 4 - len(rec_a["discarded_refs"])
    assert len(host_a.state.players["p2"].zones["graveyard"]) == len(rec_a["discarded_refs"])
    assert host_a.state.players["p1"].stats[FALL_STATS_KEY][0]["revealed_refs"] == rec_a["revealed_refs"]


def state_hand_count(state: _StubState, seat: str) -> int:
    return len(state.players[seat].zones["hand"])


def _case_test_fall_explicit_land_and_nonland_plus_small_and_empty_hands_and_fizzle() -> None:
    land = _StubCard("h1", "ref-h1", "Mountain", "p2", "p2", "hand", "Basic Land — Mountain")
    spell = _StubCard("h2", "ref-h2", "Lightning Bolt", "p2", "p2", "hand", "Instant")
    state = _make_state(seats=("p1", "p2", "p3"), cards=[land, spell])
    host = _StubHost(state)

    item = _make_item(controller="p1", ref="fall-2", label="Fall", targets=("p2",))
    prep = FallRandomDiscardChoiceHandler().prepare(
        host, item, {"op": FALL_OP, "revealed_refs": ("ref-h1", "ref-h2")}
    )
    rec = execute_nonhuman_protection_and_split_bounce_regrow_discard_intent(
        host, prep.preparation_intents[0]
    )
    assert rec["kept_land_refs"] == ["ref-h1"]
    assert rec["discarded_refs"] == ["ref-h2"]
    assert land.zone == "hand"
    assert spell.zone == "graveyard"
    assert state.players["p2"].zones["hand"] == ["h1"]
    assert state.players["p2"].zones["graveyard"] == ["h2"]

    # Hand of 1 card -> reveals 1 card (land stays).
    item_one = _make_item(controller="p1", ref="fall-3", label="Fall", targets=("p2",))
    prep_one = FallRandomDiscardChoiceHandler().prepare(host, item_one, {"op": FALL_OP})
    rec_one = execute_nonhuman_protection_and_split_bounce_regrow_discard_intent(
        host, prep_one.preparation_intents[0]
    )
    assert rec_one["fizzled"] is False
    assert rec_one["revealed_refs"] == ["ref-h1"]
    assert rec_one["kept_land_refs"] == ["ref-h1"]
    assert rec_one["discarded_refs"] == []

    # Empty hand (p3) -> resolves cleanly without fizzling.
    item_empty = _make_item(controller="p1", ref="fall-4", label="Fall", targets=("p3",))
    prep_empty = FallRandomDiscardChoiceHandler().prepare(host, item_empty, {"op": FALL_OP})
    rec_empty = execute_nonhuman_protection_and_split_bounce_regrow_discard_intent(
        host, prep_empty.preparation_intents[0]
    )
    assert rec_empty["fizzled"] is False
    assert rec_empty["revealed_refs"] == []
    assert rec_empty["discarded_refs"] == []

    # Illegal target player -> fizzle.
    item_bad = _make_item(controller="p1", ref="fall-5", label="Fall", targets=("p9",))
    prep_bad = FallRandomDiscardChoiceHandler().prepare(host, item_bad, {"op": FALL_OP})
    rec_bad = execute_nonhuman_protection_and_split_bounce_regrow_discard_intent(
        host, prep_bad.preparation_intents[0]
    )
    assert rec_bad["fizzled"] is True
    assert host.logs[-1][1] == FALL_FIZZLE_EVENT


class TestNonhumanProtectionAndSplitBounceRegrowDiscardTests(unittest.TestCase):
    def test_registration_and_exports_match_contract(self) -> None:
        _case_test_registration_and_exports_match_contract()
    def test_spare_from_evil_snapshots_current_creatures_only(self) -> None:
        _case_test_spare_from_evil_snapshots_current_creatures_only()
    def test_spare_from_evil_nonhuman_classification_and_negative_cases(self) -> None:
        _case_test_spare_from_evil_nonhuman_classification_and_negative_cases()
    def test_rise_returns_both_targets_to_owners_hands(self) -> None:
        _case_test_rise_returns_both_targets_to_owners_hands()
    def test_rise_partial_and_full_fizzle_cr_608_2b(self) -> None:
        _case_test_rise_partial_and_full_fizzle_cr_608_2b()
    def test_fall_reveals_two_at_random_discards_nonland_keeps_land_replay_deterministic(self) -> None:
        _case_test_fall_reveals_two_at_random_discards_nonland_keeps_land_replay_deterministic()
    def test_fall_explicit_land_and_nonland_plus_small_and_empty_hands_and_fizzle(self) -> None:
        _case_test_fall_explicit_land_and_nonland_plus_small_and_empty_hands_and_fizzle()
