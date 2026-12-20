"""Unit tests for Surgical Extraction and Flowering Lumberknot."""
from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any
import unittest

from quorune.characteristic_evaluation import type_parts
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.semantic_choices.graveyard_named_copy_exile_and_soulbond_attack_block_gate import (
    FloweringLumberknotGateChoiceHandler,
    GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_CHOICE_HANDLERS,
    SurgicalExtractionChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.graveyard_named_copy_exile_and_soulbond_attack_block_gate import (
    FLOWERING_LUMBERKNOT_OP,
    FLOWERING_LUMBERKNOT_STATS_KEY,
    FloweringLumberknotGateIntent,
    GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_INTENT_TYPES,
    GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_OPS,
    SURGICAL_EXTRACTION_COLORS,
    SURGICAL_EXTRACTION_MANA_VALUE,
    SURGICAL_EXTRACTION_OP,
    SURGICAL_EXTRACTION_STATS_KEY,
    SurgicalExtractionIntent,
    bind_graveyard_named_copy_exile_and_soulbond_attack_block_gate_effect,
    can_pay_phyrexian_black_with_life,
    execute_graveyard_named_copy_exile_and_soulbond_attack_block_gate_intent,
    surgical_extraction_colors,
    surgical_extraction_mana_value,
    validate_phyrexian_payment_mode,
)


@dataclass
class _StubCard:
    object_id: str
    ref: str
    printed_name: str
    owner: str
    controller: str
    zone: str
    type_line: str = "Creature — Human"
    keywords: tuple[str, ...] = ()
    granted_keywords: tuple[str, ...] = ()
    removed_keywords: tuple[str, ...] = ()
    abilities_removed: bool = False
    soulbond_suppressed: bool = False
    paired_with: str = ""
    phased_out: bool = False
    marked_damage: int = 0
    tapped: bool = False
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubPlayerState:
    life: int = 20
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "hand": [],
            "graveyard": [],
            "exile": [],
            "library": [],
            "battlefield": [],
        }
    )
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubState:
    players: dict[str, _StubPlayerState]
    cards: dict[str, _StubCard]
    annotations: list[dict[str, Any]] = field(default_factory=list)
    soulbond_pairs: list[Any] = field(default_factory=list)


class _StubHost:
    def __init__(self, state: _StubState) -> None:
        self.state = state
        self.logs: list[tuple[str, str, str, dict[str, Any]]] = []

    def _effective_card_data(self, card: _StubCard) -> dict[str, Any]:
        return {
            "name": card.printed_name,
            "type_line": card.type_line,
            "keywords": list(card.keywords) + list(card.granted_keywords),
        }

    def _type_parts(self, type_line: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
        t, s, sup = type_parts(type_line)
        return frozenset(t), frozenset(s), frozenset(sup)

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logs.append((actor, code, summary, details))


def _make_card(
    state: _StubState,
    *,
    oid: str,
    name: str,
    owner: str,
    zone: str,
    type_line: str = "Instant",
    keywords: tuple[str, ...] = (),
    paired_with: str = "",
) -> _StubCard:
    card = _StubCard(
        object_id=oid,
        ref=oid,
        printed_name=name,
        owner=owner,
        controller=owner,
        zone=zone,
        type_line=type_line,
        keywords=keywords,
        paired_with=paired_with,
    )
    state.cards[oid] = card
    state.players[owner].zones.setdefault(zone, []).append(oid)
    return card


def _ctx(
    actor: str,
    source_ref: str,
    *,
    targets: tuple[str, ...] = (),
    continuation_effect: Any = None,
) -> Any:
    return SimpleNamespace(
        actor=actor,
        controller=actor,
        source_ref=source_ref,
        targets=targets,
        context={},
        continuation_effect=continuation_effect,
    )


def _build_surgical_fixture() -> tuple[_StubHost, _StubState]:
    state = _StubState(
        players={
            "p1": _StubPlayerState(life=20),
            "p2": _StubPlayerState(life=20),
            "p3": _StubPlayerState(life=20),
        },
        cards={},
    )
    # p2 has 4 copies of "Lightning Bolt" across GY, hand, and library plus decoys.
    _make_card(state, oid="p2_gy_bolt", name="Lightning Bolt", owner="p2", zone="graveyard", type_line="Instant")
    _make_card(state, oid="p2_gy_island", name="Island", owner="p2", zone="graveyard", type_line="Basic Land — Island")
    _make_card(state, oid="p2_gy_vents", name="Steam Vents", owner="p2", zone="graveyard", type_line="Land — Island Mountain")
    _make_card(state, oid="p2_hand_bolt", name="Lightning Bolt", owner="p2", zone="hand", type_line="Instant")
    _make_card(state, oid="p2_hand_decoy", name="Counterspell", owner="p2", zone="hand", type_line="Instant")
    _make_card(state, oid="p2_lib_bolt_1", name="Lightning Bolt", owner="p2", zone="library", type_line="Instant")
    _make_card(state, oid="p2_lib_bolt_2", name="Lightning Bolt", owner="p2", zone="library", type_line="Instant")
    _make_card(state, oid="p2_lib_decoy_1", name="Mountain", owner="p2", zone="library", type_line="Basic Land — Mountain")
    _make_card(state, oid="p2_lib_decoy_2", name="Snapcaster Mage", owner="p2", zone="library", type_line="Creature — Human Wizard")
    # p3 also has a Lightning Bolt in graveyard — must NOT be touched when targeting p2's Bolt.
    _make_card(state, oid="p3_gy_bolt", name="Lightning Bolt", owner="p3", zone="graveyard", type_line="Instant")
    return _StubHost(state), state


class GraveyardNamedCopyExileAndSoulbondAttackBlockGateTests(unittest.TestCase):
    def test_wire_specs_and_choice_registry_load_cleanly(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        all_face_names = {name for h in handlers for name in h.face_names}
        self.assertIn("Surgical Extraction", all_face_names)
        self.assertIn("Flowering Lumberknot", all_face_names)
        reg = SemanticChoiceRegistry(())
        for h in GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_CHOICE_HANDLERS:
            reg.register(h)
        self.assertIsInstance(reg.handler_for_operation(SURGICAL_EXTRACTION_OP), SurgicalExtractionChoiceHandler)
        self.assertIsInstance(reg.handler_for_operation(FLOWERING_LUMBERKNOT_OP), FloweringLumberknotGateChoiceHandler)
        self.assertEqual(
            GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_OPS,
            frozenset({SURGICAL_EXTRACTION_OP, FLOWERING_LUMBERKNOT_OP}),
        )
        self.assertEqual(
            GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_INTENT_TYPES,
            (SurgicalExtractionIntent, FloweringLumberknotGateIntent),
        )

    def test_surgical_extraction_exiles_selected_copies_from_gy_hand_library_and_shuffles(self) -> None:
        host, state = _build_surgical_fixture()
        handler = SurgicalExtractionChoiceHandler()
        prep = handler.prepare(
            host,
            _ctx("p1", "se_1", targets=("p2_gy_bolt",)),
            {"op": SURGICAL_EXTRACTION_OP, "player": "p1", "source_ref": "se_1", "target_ref": "p2_gy_bolt"},
        )
        self.assertIsNone(prep.auto_continue)
        self.assertIsNotNone(prep.request)
        self.assertEqual(
            set(prep.request.choice.legal_refs),
            {"p2_gy_bolt", "p2_hand_bolt", "p2_lib_bolt_1", "p2_lib_bolt_2"},
        )
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.visibility, "actor_private")

        comp = handler.complete(
            host,
            _ctx("p1", "se_1", continuation_effect=prep.continuation_effect),
            prep.request,
            {"selected_refs": ["p2_gy_bolt", "p2_hand_bolt", "p2_lib_bolt_1", "p2_lib_bolt_2"]},
        )
        self.assertEqual(len(comp.intents), 1)
        rec = execute_graveyard_named_copy_exile_and_soulbond_attack_block_gate_intent(host, comp.intents[0])
        self.assertFalse(rec["fizzled"])
        self.assertTrue(rec["shuffled"])
        self.assertEqual(
            set(state.players["p2"].zones["exile"]),
            {"p2_gy_bolt", "p2_hand_bolt", "p2_lib_bolt_1", "p2_lib_bolt_2"},
        )
        self.assertNotIn("p2_gy_bolt", state.players["p2"].zones["graveyard"])
        self.assertNotIn("p2_hand_bolt", state.players["p2"].zones["hand"])
        self.assertEqual(state.players["p2"].stats["library_shuffle_count"], 1)
        self.assertEqual(len(state.players["p1"].stats[SURGICAL_EXTRACTION_STATS_KEY]), 1)

    def test_surgical_extraction_allows_zero_or_partial_selection_and_still_shuffles(self) -> None:
        host, state = _build_surgical_fixture()
        handler = SurgicalExtractionChoiceHandler()
        prep = handler.prepare(
            host,
            _ctx("p1", "se_2", targets=("p2_gy_bolt",)),
            {"op": SURGICAL_EXTRACTION_OP, "player": "p1", "source_ref": "se_2", "target_ref": "p2_gy_bolt"},
        )
        # Ruling 2011-06-01: Choosing 0 cards (leaving even the targeted card) is legal and still shuffles.
        comp = handler.complete(
            host,
            _ctx("p1", "se_2", continuation_effect=prep.continuation_effect),
            prep.request,
            {"selected_refs": []},
        )
        rec = execute_graveyard_named_copy_exile_and_soulbond_attack_block_gate_intent(host, comp.intents[0])
        self.assertEqual(rec["exiled_refs"], ())
        self.assertTrue(rec["shuffled"])
        self.assertIn("p2_gy_bolt", state.players["p2"].zones["graveyard"])
        self.assertEqual(state.players["p2"].zones["exile"], [])
        self.assertEqual(state.players["p2"].stats["library_shuffle_count"], 1)

    def test_surgical_extraction_rejects_basic_land_and_fizzles_without_shuffle(self) -> None:
        host, state = _build_surgical_fixture()
        handler = SurgicalExtractionChoiceHandler()
        prep = handler.prepare(
            host,
            _ctx("p1", "se_3", targets=("p2_gy_island",)),
            {"op": SURGICAL_EXTRACTION_OP, "player": "p1", "source_ref": "se_3", "target_ref": "p2_gy_island"},
        )
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.auto_continue.reason, "target_is_basic_land")
        comp = handler.complete(
            host,
            _ctx("p1", "se_3", continuation_effect=prep.continuation_effect),
            prep.request,
            {},
        )
        rec = execute_graveyard_named_copy_exile_and_soulbond_attack_block_gate_intent(host, comp.intents[0])
        self.assertTrue(rec["fizzled"])
        self.assertFalse(rec["shuffled"])
        self.assertEqual(state.players["p2"].stats.get("library_shuffle_count", 0), 0)

    def test_surgical_extraction_allows_nonbasic_land_target(self) -> None:
        host, state = _build_surgical_fixture()
        handler = SurgicalExtractionChoiceHandler()
        prep = handler.prepare(
            host,
            _ctx("p1", "se_4", targets=("p2_gy_vents",)),
            {"op": SURGICAL_EXTRACTION_OP, "player": "p1", "source_ref": "se_4", "target_ref": "p2_gy_vents"},
        )
        self.assertIsNone(prep.auto_continue)
        self.assertEqual(prep.request.choice.legal_refs, ("p2_gy_vents",))

    def test_surgical_extraction_phyrexian_payment_life_bound_mv_and_color(self) -> None:
        host, state = _build_surgical_fixture()
        self.assertEqual(surgical_extraction_mana_value(), SURGICAL_EXTRACTION_MANA_VALUE)
        self.assertEqual(surgical_extraction_colors(), SURGICAL_EXTRACTION_COLORS)
        self.assertTrue(can_pay_phyrexian_black_with_life(host, "p1"))
        self.assertEqual(validate_phyrexian_payment_mode(host, "p1", "life"), "life")

        state.players["p1"].life = 1
        self.assertFalse(can_pay_phyrexian_black_with_life(host, "p1"))
        with self.assertRaises(Exception):
            validate_phyrexian_payment_mode(host, "p1", "life")
        # Paying with {B} mana is still legal at 1 life.
        self.assertEqual(validate_phyrexian_payment_mode(host, "p1", "mana"), "mana")

    def test_surgical_extraction_private_search_and_illegal_ref_rejection(self) -> None:
        host, _state = _build_surgical_fixture()
        handler = SurgicalExtractionChoiceHandler()
        prep = handler.prepare(
            host,
            _ctx("p1", "se_5", targets=("p2_gy_bolt",)),
            {"op": SURGICAL_EXTRACTION_OP, "player": "p1", "source_ref": "se_5", "target_ref": "p2_gy_bolt"},
        )
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        self.assertNotIn("p2_hand_decoy", prep.request.public_context)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host,
                _ctx("p1", "se_5", continuation_effect=prep.continuation_effect),
                prep.request,
                {"selected_refs": ["p2_hand_decoy"]},
            )

    def test_surgical_extraction_multiplayer_only_searches_target_owner_zones(self) -> None:
        host, state = _build_surgical_fixture()
        handler = SurgicalExtractionChoiceHandler()
        prep = handler.prepare(
            host,
            _ctx("p1", "se_6", targets=("p2_gy_bolt",)),
            {"op": SURGICAL_EXTRACTION_OP, "player": "p1", "source_ref": "se_6", "target_ref": "p2_gy_bolt"},
        )
        self.assertNotIn("p3_gy_bolt", prep.request.choice.legal_refs)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host,
                _ctx("p1", "se_6", continuation_effect=prep.continuation_effect),
                prep.request,
                {"selected_refs": ["p3_gy_bolt"]},
            )
        self.assertIn("p3_gy_bolt", state.players["p3"].zones["graveyard"])

    def test_surgical_extraction_deterministic_replay_and_bind_effect(self) -> None:
        host, state = _build_surgical_fixture()
        item = SimpleNamespace(
            controller="p1",
            source_object_id="se_7",
            ref="se_stack_7",
            targets=("p2_gy_bolt",),
            context={"source_ref": "se_7"},
        )
        bound = bind_graveyard_named_copy_exile_and_soulbond_attack_block_gate_effect(
            host,
            item,
            {"op": SURGICAL_EXTRACTION_OP, "player": "$controller"},
        )
        self.assertEqual(bound["player"], "p1")
        self.assertEqual(bound["source_ref"], "se_7")
        self.assertEqual(bound["target_ref"], "p2_gy_bolt")

        intent = SurgicalExtractionIntent(
            controller="p1",
            source_ref="se_7",
            target_ref="p2_gy_bolt",
            target_owner="p2",
            target_name="Lightning Bolt",
            selected_refs=("p2_gy_bolt", "p2_lib_bolt_1"),
        )
        rec = execute_graveyard_named_copy_exile_and_soulbond_attack_block_gate_intent(host, intent)
        self.assertEqual(rec["exiled_refs"], ("p2_gy_bolt", "p2_lib_bolt_1"))
        self.assertEqual(len(state.players["p2"].zones["library"]), 3)

    def _build_lumberknot_fixture(self) -> tuple[_StubHost, _StubState, _StubCard, _StubCard]:
        state = _StubState(
            players={
                "p1": _StubPlayerState(life=20),
                "p2": _StubPlayerState(life=20),
            },
            cards={},
        )
        knot = _make_card(
            state,
            oid="knot_1",
            name="Flowering Lumberknot",
            owner="p1",
            zone="battlefield",
            type_line="Creature — Treefolk",
        )
        partner = _make_card(
            state,
            oid="sb_1",
            name="Silverblade Paladin",
            owner="p1",
            zone="battlefield",
            type_line="Creature — Human Knight",
            keywords=("soulbond", "double strike"),
        )
        return _StubHost(state), state, knot, partner

    def test_lumberknot_blocks_attack_and_block_when_unpaired(self) -> None:
        host, state, _knot, _partner = self._build_lumberknot_fixture()
        handler = FloweringLumberknotGateChoiceHandler()
        for action in ("declare_attack", "declare_block"):
            prep = handler.prepare(
                host,
                _ctx("p1", "knot_1"),
                {"op": FLOWERING_LUMBERKNOT_OP, "player": "p1", "source_ref": "knot_1", "action_type": action},
            )
            self.assertIsNotNone(prep.auto_continue)
            self.assertEqual(prep.auto_continue.reason, "not_paired")
            rec = execute_graveyard_named_copy_exile_and_soulbond_attack_block_gate_intent(
                host, prep.preparation_intents[0]
            )
            self.assertFalse(rec["allowed"])
            self.assertFalse(rec["paired"])
        self.assertEqual(len(state.players["p1"].stats[FLOWERING_LUMBERKNOT_STATS_KEY]), 2)

    def test_lumberknot_allows_attack_and_block_when_paired_with_soulbond_creature(self) -> None:
        host, _state, knot, partner = self._build_lumberknot_fixture()
        knot.paired_with = partner.ref
        partner.paired_with = knot.ref
        handler = FloweringLumberknotGateChoiceHandler()
        for action in ("declare_attack", "declare_block"):
            prep = handler.prepare(
                host,
                _ctx("p1", "knot_1"),
                {"op": FLOWERING_LUMBERKNOT_OP, "player": "p1", "source_ref": "knot_1", "action_type": action},
            )
            rec = execute_graveyard_named_copy_exile_and_soulbond_attack_block_gate_intent(
                host, prep.preparation_intents[0]
            )
            self.assertTrue(rec["allowed"])
            self.assertTrue(rec["paired"])
            self.assertTrue(rec["partner_has_soulbond"])
            self.assertEqual(rec["partner_ref"], "sb_1")

    def test_lumberknot_post_declaration_unpaired_remains_in_combat(self) -> None:
        # Ruling 2012-05-01: Becoming unpaired after declaration does NOT stop attacking/blocking.
        host, _state, knot, _partner = self._build_lumberknot_fixture()
        knot.paired_with = ""
        handler = FloweringLumberknotGateChoiceHandler()
        prep = handler.prepare(
            host,
            _ctx("p1", "knot_1"),
            {
                "op": FLOWERING_LUMBERKNOT_OP,
                "player": "p1",
                "source_ref": "knot_1",
                "action_type": "post_declaration_check",
            },
        )
        rec = execute_graveyard_named_copy_exile_and_soulbond_attack_block_gate_intent(
            host, prep.preparation_intents[0]
        )
        self.assertTrue(rec["allowed"])
        self.assertFalse(rec["paired"])
        self.assertEqual(rec["reason"], "already_declared_remains_in_combat")

    def test_lumberknot_partner_losing_soulbond_stays_paired_but_cannot_attack_or_block(self) -> None:
        # Ruling 2012-05-01: Partner losing soulbond leaves Lumberknot paired but unable to attack/block.
        host, _state, knot, partner = self._build_lumberknot_fixture()
        knot.paired_with = partner.ref
        partner.paired_with = knot.ref
        partner.soulbond_suppressed = True
        handler = FloweringLumberknotGateChoiceHandler()
        prep = handler.prepare(
            host,
            _ctx("p1", "knot_1"),
            {"op": FLOWERING_LUMBERKNOT_OP, "player": "p1", "source_ref": "knot_1", "action_type": "declare_attack"},
        )
        rec = execute_graveyard_named_copy_exile_and_soulbond_attack_block_gate_intent(
            host, prep.preparation_intents[0]
        )
        self.assertTrue(rec["paired"])
        self.assertFalse(rec["partner_has_soulbond"])
        self.assertFalse(rec["allowed"])
        self.assertEqual(rec["reason"], "partner_lacks_soulbond")

    def test_lumberknot_multiplayer_and_invalid_action_rejected(self) -> None:
        host, _state, _knot, _partner = self._build_lumberknot_fixture()
        handler = FloweringLumberknotGateChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                host,
                _ctx("p1", "knot_1"),
                {"op": FLOWERING_LUMBERKNOT_OP, "player": "p1", "source_ref": "knot_1", "action_type": "invalid_phase"},
            )

    def test_lumberknot_deterministic_replay_and_bind_effect(self) -> None:
        host, state, knot, partner = self._build_lumberknot_fixture()
        knot.paired_with = partner.ref
        item = SimpleNamespace(
            controller="p1",
            source_object_id="knot_1",
            ref="knot_stack_1",
            targets=(),
            context={"source_ref": "knot_1"},
        )
        bound = bind_graveyard_named_copy_exile_and_soulbond_attack_block_gate_effect(
            host,
            item,
            {"op": FLOWERING_LUMBERKNOT_OP, "player": "$controller"},
        )
        self.assertEqual(bound["player"], "p1")
        self.assertEqual(bound["source_ref"], "knot_1")
        intent = FloweringLumberknotGateIntent(
            controller="p1",
            source_ref="knot_1",
            action_type="declare_attack",
            partner_ref="sb_1",
            paired=True,
            partner_has_soulbond=True,
            allowed=True,
            reason="paired_with_soulbond_creature",
        )
        rec = execute_graveyard_named_copy_exile_and_soulbond_attack_block_gate_intent(host, intent)
        self.assertTrue(rec["allowed"])
        self.assertEqual(len(state.players["p1"].stats[FLOWERING_LUMBERKNOT_STATS_KEY]), 1)


if __name__ == "__main__":
    unittest.main()
